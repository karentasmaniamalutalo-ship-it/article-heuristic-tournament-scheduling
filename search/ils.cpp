// Tournament-seeded iterated local search for weighted tardiness with sequence-dependent setups on
// m unrelated machines with eligibility; optional lexicographic second criterion (makespan incl. clearing).
//
// Input (text, stdin):
//   n m M lex              M = number of setup classes (materials); lex = 1: minimize (tardiness, makespan)
//   w_0 .. w_{n-1}          weights (real)
//   d_0 .. d_{n-1}          due times (integer; use a huge value for "no due date")
//   c_0 .. c_{n-1}          setup class of each job, 1..M
//   m lines: p_k0 .. p_k,n-1   processing time on machine k (-1 = not eligible)
//   shared                  1 if all machines share one setup matrix
//   (shared ? 1 : m) blocks of (M+1) lines of M+1 integers: row 0 = before a machine's first job,
//                           column 0 = clearing after its last job, entry [a][b] = setup from class a to b
//   m lines: len j_1 .. j_len  starting sequence on each machine
// Arguments: time_limit_s seed destroy temp_factor [max_iterations] [restart_after] [perturbation_mode]
//   restart_after: after this many iterations without a new best, continue from the best with a strong perturbation (0 = never)
//   perturbation_mode: 0 destroy-and-rebuild (default), 1 random moves, 2 alternate both, 3 double-bridge, 4 alternate 0 and 3
// Moves within a machine are evaluated in O(log n): for each suffix of the current sequence the slacks of its jobs are
// kept sorted with prefix sums of weights, so the weighted tardiness of a run of jobs that all finish delta later is
// found by binary search; only the jobs whose predecessor changes are timed explicitly.
// Options (environment variables; with none set the search is the earlier one, with faster move evaluation):
//   BLK=l        longest block moved by the block neighbourhood (default 3); SEPBLK=1: each length 2..BLK is its own neighbourhood
//   MS=1         multi-start: after restart_after iterations without improving the current solution, start again
//                from a randomized insertion solution (jobs in random order, each at its best position)
//   FILT=p       setup-variation filter (after Subramanian and Farias, 2017), for job-specific shared setups only: during
//                the first LEARN=300 iterations every move is evaluated and the setup change of each applied improving move
//                is recorded per neighbourhood; afterwards a move is evaluated only if its setup change is at most the
//                p-th percentile of those changes (p = 95 or 99 in the article)
//   CAND=c       candidate lists (job-specific shared setups, without FILT): a block move is evaluated only if it puts
//                the block next to one of the c jobs with the shortest setup into its first job or out of its last job;
//                CANDMIN=l: shortest block they apply to (default 2). FILTOR=1: pass a move if either test passes
//   ALT=1        alternate the earlier search (blocks of up to 3 jobs, temperature ALTTF=0.5, destroy ALTD=6, restart
//                from the best after ALTR=300 iterations) with the settings above; tested, not used in the article
//   FBREAK=1     the earlier move order; with no other option set this reproduces the earlier search's sequences exactly
//   FASTN=0      the original O(n) move evaluation; CHECK=1 recompute accepted moves, CHECK=2 every evaluated move (testing)
//   REV, DPW, POLISH, PLATE, SIDE, VND, FULLEND: variants tested and not used
// Setting of the article: BLK=15 SEPBLK=1 MS=1 FILT=95, arguments: destroy 8, temperature 0, max_iterations 0
// (none), restart_after 400, perturbation_mode 0; on Cicirello's instances five of the ten runs use FILT=99.
// Output: "tardiness makespan iterations seconds_to_best", then m lines "len j_1 .. j_len".
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;

static int n, m, M, lex;
static vector<double> w; static vector<ll> d; static vector<int> cls;
static vector<vector<ll>> p;
static vector<vector<ll>> S; static int shared_;
static const double EPS = 1e-7;

static inline ll st(int k, int prevJob, int j) { const auto& X = S[shared_ ? 0 : k]; int a = prevJob < 0 ? 0 : cls[prevJob]; return X[(size_t)a * (M + 1) + cls[j]]; }
static inline ll clr(int k, int lastJob) { if (lastJob < 0) return 0; const auto& X = S[shared_ ? 0 : k]; return X[(size_t)cls[lastJob] * (M + 1)]; }
static inline bool ok(int j, int k) { return p[k][j] >= 0; }

struct Cost { double t = 0, e = 0; };
static inline bool lessC(const Cost& a, const Cost& b) { return a.t < b.t - EPS || (lex && fabs(a.t - b.t) <= EPS && a.e < b.e - 0.5); }
// partial tardiness z already exceeds what an improvement on machine k allows
static inline bool cutT(double z, double bt) { return lex ? z > bt + EPS : z >= bt - EPS; }

struct Sol { vector<vector<int>> q; vector<Cost> c; double T = 0, Esum = 0; vector<char> dirty; };
static double cmaxExcept(const Sol& s, int k1, int k2) { double x = 0; for (int k = 0; k < (int)s.c.size(); k++) if (k != k1 && k != k2) x = max(x, s.c[k].e); return x; }
// does replacing machine k1 (and k2) costs by z1 (and z2) improve (tardiness, makespan, sum of ends)?
static bool improves(const Sol& s, int k1, const Cost& z1, int k2 = -1, const Cost* z2 = nullptr) {
    double dT = z1.t - s.c[k1].t + (k2 >= 0 ? z2->t - s.c[k2].t : 0);
    if (dT < -EPS) return true; if (dT > EPS || !lex) return false;
    double other = cmaxExcept(s, k1, k2);
    double oldC = max(other, max(s.c[k1].e, k2 >= 0 ? s.c[k2].e : 0.0)), newC = max(other, max(z1.e, k2 >= 0 ? z2->e : 0.0));
    if (newC < oldC - 0.5) return true; if (newC > oldC + 0.5) return false;
    double dE = z1.e - s.c[k1].e + (k2 >= 0 ? z2->e - s.c[k2].e : 0);
    return dE < -0.5;
}

static Cost seqCost(int k, const vector<int>& q) {
    ll t = 0; int prev = -1; double z = 0;
    for (int j : q) { t += st(k, prev, j) + p[k][j]; if (t > d[j]) z += w[j] * (double)(t - d[j]); prev = j; }
    Cost c; c.t = z; c.e = q.empty() ? 0 : (double)(t + clr(k, prev)); return c;
}
static void evalAll(Sol& s) { s.T = 0; s.Esum = 0; for (int k = 0; k < m; k++) { s.c[k] = seqCost(k, s.q[k]); s.T += s.c[k].t; s.Esum += s.c[k].e; } }
static double cmax(const Sol& s) { double x = 0; for (auto& c : s.c) x = max(x, c.e); return x; }
// solution order: tardiness, then makespan (lex), with sum of machine ends as a tie-break
static bool better(const Sol& a, const Sol& b) {
    if (a.T < b.T - EPS) return true; if (a.T > b.T + EPS) return false;
    if (!lex) return false;
    double ca = cmax(a), cb = cmax(b);
    if (ca < cb - 0.5) return true; if (ca > cb + 0.5) return false;
    return a.Esum < b.Esum - 0.5;
}

static void prefix(int k, const vector<int>& q, vector<ll>& T, vector<double>& C) {
    T.resize(q.size()); C.resize(q.size()); ll t = 0; int prev = -1; double z = 0;
    for (size_t i = 0; i < q.size(); i++) { int j = q[i]; t += st(k, prev, j) + p[k][j]; if (t > d[j]) z += w[j] * (double)(t - d[j]); T[i] = t; C[i] = z; prev = j; }
}
// cost of q with j inserted at pos; stops early (returns t > bound) when tardiness already exceeds bound
static Cost insertCost(int k, const vector<int>& q, const vector<ll>& T, const vector<double>& C, int j, int pos, double bt) {
    ll t = pos > 0 ? T[pos - 1] : 0; double z = pos > 0 ? C[pos - 1] : 0; int prev = pos > 0 ? q[pos - 1] : -1;
    t += st(k, prev, j) + p[k][j]; if (t > d[j]) z += w[j] * (double)(t - d[j]); prev = j;
    Cost c; if (cutT(z, bt)) { c.t = z; c.e = 1e300; return c; }
    for (size_t i = pos; i < q.size(); i++) { int x = q[i]; t += st(k, prev, x) + p[k][x]; if (t > d[x]) z += w[x] * (double)(t - d[x]); prev = x; if (cutT(z, bt)) { c.t = z; c.e = 1e300; return c; } }
    c.t = z; c.e = (double)(t + clr(k, prev)); return c;
}

static mt19937_64 rng;
static int BLK = 3, REV = 0, FASTN = 1;   // longest block for block moves; 1 = also try segment reversal (2-opt)


// ---- fast evaluation of moves within one machine ----
// For the current sequence of a machine: completion times T, cumulative tardiness C, and for every suffix i the sorted
// slacks d_j - T_j of its jobs with positive weight, with prefix sums of w and w * slack. If the jobs from position i on
// keep their order and predecessors but all finish delta later, their tardiness is f(i, delta) = sum over slack < delta of
// w (delta - slack), found by binary search. A move then costs O(log n) to evaluate: the few jobs whose predecessor changes
// are timed explicitly, and every unchanged run of the sequence is a shifted segment f(i, delta) - f(j + 1, delta).
struct Fast {
    int L = 0; vector<ll> T; vector<double> C; vector<double> sg, W, WS; vector<int> len;
    vector<pair<double,double>> buf;
    static inline long long nb = 0, ne = 0;
    void build(int k, const vector<int>& q) { nb++;
        L = q.size(); prefix(k, q, T, C);
        size_t R = (size_t)L + 1; if (sg.size() < R * R) { sg.resize(R * R); W.resize(R * (R + 1)); WS.resize(R * (R + 1)); } len.resize(R);
        buf.clear(); len[L] = 0; W[(size_t)L * (R + 1)] = 0; WS[(size_t)L * (R + 1)] = 0;
        for (int i = L - 1; i >= 0; i--) {
            int j = q[i];
            if (w[j] > 0) { pair<double,double> e((double)(d[j] - T[i]), w[j]); buf.insert(lower_bound(buf.begin(), buf.end(), e, [](const pair<double,double>& x, const pair<double,double>& y) { return x.first < y.first; }), e); }
            double* row = &sg[(size_t)i * R]; double* Wr = &W[(size_t)i * (R + 1)]; double* Sr = &WS[(size_t)i * (R + 1)];
            Wr[0] = 0; Sr[0] = 0; int ln = buf.size(); len[i] = ln;
            for (int r = 0; r < ln; r++) { row[r] = buf[r].first; Wr[r + 1] = Wr[r] + buf[r].second; Sr[r + 1] = Sr[r] + buf[r].second * buf[r].first; }
        }
    }
    inline double f(int i, ll delta) const {          // tardiness of positions i..L-1 when they finish delta later
        if (i >= L) return 0; size_t R = (size_t)L + 1; int ln = len[i]; if (!ln) return 0; const double* row = &sg[(size_t)i * R];
        if ((double)delta <= row[0]) return 0;
        double dv = (double)delta; int idx = lower_bound(row, row + ln, dv) - row;
        return dv * W[(size_t)i * (R + 1) + idx] - WS[(size_t)i * (R + 1) + idx];
    }
    inline double seg(int i, int j, ll delta) const { return i > j ? 0 : f(i, delta) - f(j + 1, delta); }   // positions i..j
};
// timing helper: append job x after prev at time t
#define STEP(x) { int x_ = (x); t += st(k, prev, x_) + p[k][x_]; if (t > d[x_]) z += w[x_] * (double)(t - d[x_]); prev = x_; }

// move the block q[a..a+l-1] (l = 1: one job) before q[b] (b < a) or after q[b] (b >= a + l); returns the machine cost
static inline Cost blockEval(int k, const vector<int>& q, const Fast& F, int a, int l, int b) { Fast::ne++;
    const int L = F.L; ll t; double z; int prev; Cost c;
    auto start = [&](int i) { t = i > 0 ? F.T[i - 1] : 0; z = i > 0 ? F.C[i - 1] : 0; prev = i > 0 ? q[i - 1] : -1; };
    auto block = [&]() { STEP(q[a]); ll dB = t - F.T[a]; if (l > 1) { z += F.seg(a + 1, a + l - 1, dB); t = F.T[a + l - 1] + dB; prev = q[a + l - 1]; } };
    auto tail = [&](int i) {          // q[i..] follows prev, unchanged order after q[i]
        if (i < L) { STEP(q[i]); ll d2 = t - F.T[i]; z += F.f(i + 1, d2); c.e = (double)(F.T[L - 1] + d2 + clr(k, q[L - 1])); }
        else c.e = (double)(t + clr(k, prev));
    };
    if (b < a) {
        start(b); block();
        STEP(q[b]); ll d1 = t - F.T[b]; z += F.seg(b + 1, a - 1, d1); t = F.T[a - 1] + d1; prev = q[a - 1];
        tail(a + l);
    } else {
        start(a);
        STEP(q[a + l]); ll d1 = t - F.T[a + l]; z += F.seg(a + l + 1, b, d1); t = F.T[b] + d1; prev = q[b];
        block(); tail(b + 1);
    }
    c.t = z; return c;
}
// swap q[a] and q[b], b >= a + 2
static inline Cost swapEval(int k, const vector<int>& q, const Fast& F, int a, int b) {
    const int L = F.L; ll t = a > 0 ? F.T[a - 1] : 0; double z = a > 0 ? F.C[a - 1] : 0; int prev = a > 0 ? q[a - 1] : -1; Cost c;
    STEP(q[b]); STEP(q[a + 1]); ll d1 = t - F.T[a + 1]; z += F.seg(a + 2, b - 1, d1); t = F.T[b - 1] + d1; prev = q[b - 1];
    STEP(q[a]);
    if (b + 1 < L) { STEP(q[b + 1]); ll d2 = t - F.T[b + 1]; z += F.f(b + 2, d2); c.e = (double)(F.T[L - 1] + d2 + clr(k, q[L - 1])); }
    else c.e = (double)(t + clr(k, prev));
    c.t = z; return c;
}
static int CHECK = 0, CAND = 0, CANDMIN = 2, FBREAK = 0;
static vector<vector<char>> predC, succC;   // predC[x][y]: y is among the CAND jobs with the smallest setup into x; succC likewise out of x
static void buildCand() {
    predC.assign(n, vector<char>(n, 0)); succC.assign(n, vector<char>(n, 0));
    for (int x = 0; x < n; x++) {
        vector<pair<ll,int>> in, out;
        for (int y = 0; y < n; y++) if (y != x) { in.push_back({st(0, y, x), y}); out.push_back({st(0, x, y), y}); }
        sort(in.begin(), in.end()); sort(out.begin(), out.end());
        for (int r = 0; r < min(CAND, (int)in.size()); r++) { predC[x][in[r].second] = 1; succC[x][out[r].second] = 1; }
    }
}
static void applyBlock(vector<int>& q, int a, int l, int b) {
    vector<int> blk(q.begin() + a, q.begin() + a + l);
    if (b < a) { q.erase(q.begin() + a, q.begin() + a + l); q.insert(q.begin() + b, blk.begin(), blk.end()); }
    else { q.insert(q.begin() + b + 1, blk.begin(), blk.end()); q.erase(q.begin() + a, q.begin() + a + l); }
}
static void accept(Sol& s, int k, const Cost& c) {
    if (CHECK) { Cost r = seqCost(k, s.q[k]); if (fabs(r.t - c.t) > 1e-6 || fabs(r.e - c.e) > 0.5) { fprintf(stderr, "fast eval mismatch: %f %f vs %f %f\n", c.t, c.e, r.t, r.e); exit(3); } }
    s.T += c.t - s.c[k].t; s.Esum += c.e - s.c[k].e; s.c[k] = c;
}
// N0 + N2 fast: insert a block of 1..BLK jobs elsewhere on its machine

// ---- setup-variation filter (after Subramanian and Farias): a move is evaluated only if the change in total setup
// time it causes is at most a threshold for its neighbourhood; the thresholds are a percentile of the setup changes of
// the improving moves applied during a learning phase in which all moves are evaluated.
static int FILT = 0, FILTOR = 0, learning = 0, FILTON = 0;   // FILT = percentile (1..100); FILTOR = 1: pass if candidate OR within threshold
static vector<vector<ll>> obsDs; static vector<ll> thrDs;    // index 0 = swap, l = block of l jobs
static inline ll arcS(int k, int x, int y) { return y < 0 ? clr(k, x) : st(k, x, y); }   // y = -1: end of the machine
static inline ll dsBlock(int k, const vector<int>& q, int a, int l, int b) {
    int L = q.size(); int pa = a > 0 ? q[a - 1] : -1, nx = a + l < L ? q[a + l] : -1, f = q[a], e = q[a + l - 1];
    ll d = arcS(k, pa, nx) - arcS(k, pa, f) - arcS(k, e, nx);
    if (b < a) { int pb = b > 0 ? q[b - 1] : -1; d += arcS(k, pb, f) + arcS(k, e, q[b]) - arcS(k, pb, q[b]); }
    else { int nb = b + 1 < L ? q[b + 1] : -1; d += arcS(k, q[b], f) + arcS(k, e, nb) - arcS(k, q[b], nb); }
    return d;
}
static inline ll dsSwap(int k, const vector<int>& q, int a, int b) {   // b >= a + 2
    int L = q.size(); int pa = a > 0 ? q[a - 1] : -1, nb = b + 1 < L ? q[b + 1] : -1;
    return arcS(k, pa, q[b]) + arcS(k, q[b], q[a + 1]) + arcS(k, q[b - 1], q[a]) + arcS(k, q[a], nb)
         - arcS(k, pa, q[a]) - arcS(k, q[a], q[a + 1]) - arcS(k, q[b - 1], q[b]) - arcS(k, q[b], nb);
}
static void finishLearning(int maxl) {
    thrDs.assign(maxl + 1, LLONG_MAX);
    for (int l = 0; l <= maxl && l < (int)obsDs.size(); l++) {
        auto v = obsDs[l]; if (v.size() < 5) continue; sort(v.begin(), v.end());
        thrDs[l] = v[min(v.size() - 1, (size_t)((FILT / 100.0) * (v.size() - 1) + 0.5))];
    }
    learning = 0; FILTON = 1;
    if (getenv("STATS")) { fprintf(stderr, "observations:"); for (auto& v : obsDs) fprintf(stderr, " %zu", v.size()); fprintf(stderr, "\n"); }
}

static Fast F_;
static bool blockFast(Sol& s, int lmin, int lmax) {
    bool any = false; Fast& F = F_;
    for (int k = 0; k < m; k++) {
        if (!s.dirty[k]) continue;
        auto& q = s.q[k]; F.build(k, q);
        for (int l = lmin; l <= lmax; l++) for (int a = 0; a + l <= (int)q.size(); a++) {
            int L = q.size();
            for (int b = 0; b < L; b++) {
                if (b >= a && b < a + l) continue;          // inside the block
                bool candOk = true;
                if (CAND && l >= CANDMIN) {                 // only moves that create a short setup at one end of the block
                    int np = b < a ? (b > 0 ? q[b - 1] : -1) : q[b], ns = b < a ? q[b] : (b + 1 < L ? q[b + 1] : -1);
                    if (np >= 0 && ns >= 0 && !predC[q[a]][np] && !succC[q[a + l - 1]][ns]) candOk = false;
                }
                if (FILTON) { bool f = l < (int)thrDs.size() && dsBlock(k, q, a, l, b) <= thrDs[l]; candOk = (FILTOR && CAND && l >= CANDMIN) ? (candOk || f) : f; }
                if (!candOk) continue;
                Cost c = blockEval(k, q, F, a, l, b);
                if (CHECK == 2) { vector<int> qq = q; applyBlock(qq, a, l, b); Cost r = seqCost(k, qq); if (fabs(r.t - c.t) > 1e-6 || fabs(r.e - c.e) > 0.5) { fprintf(stderr, "block eval mismatch a=%d l=%d b=%d L=%d: %f %f vs %f %f\n", a, l, b, (int)q.size(), c.t, c.e, r.t, r.e); exit(4); } }
                if (improves(s, k, c)) { if (learning) { if ((int)obsDs.size() <= l) obsDs.resize(l + 1); obsDs[l].push_back(dsBlock(k, q, a, l, b)); } applyBlock(q, a, l, b); accept(s, k, c); F.build(k, q); any = true; if (FBREAK) break; }
            }
        }
    }
    return any;
}
static bool swapFast(Sol& s) {
    bool any = false; Fast& F = F_;
    for (int k = 0; k < m; k++) {
        if (!s.dirty[k]) continue;
        auto& q = s.q[k]; int L = q.size(); if (L < 3) continue; F.build(k, q);
        for (int a = 0; a < L - 1; a++) for (int b = a + 1; b < L; b++) {
            if (b == a + 1 && !FBREAK) continue;          // adjacent swaps only in the old move order (they are also insertions)
            if (FILTON && b > a + 1 && !(dsSwap(k, q, a, b) <= thrDs[0])) continue;
            Cost c = b == a + 1 ? blockEval(k, q, F, a, 1, a + 1) : swapEval(k, q, F, a, b);
            if (CHECK == 2) { vector<int> qq = q; swap(qq[a], qq[b]); Cost r = seqCost(k, qq); if (fabs(r.t - c.t) > 1e-6 || fabs(r.e - c.e) > 0.5) { fprintf(stderr, "swap eval mismatch a=%d b=%d: %f %f vs %f %f\n", a, b, c.t, c.e, r.t, r.e); exit(4); } }
            if (improves(s, k, c)) { if (learning && b > a + 1) { if (obsDs.empty()) obsDs.resize(1); obsDs[0].push_back(dsSwap(k, q, a, b)); } swap(q[a], q[b]); accept(s, k, c); F.build(k, q); any = true; }
        }
    }
    return any;
}

// --- neighbourhoods: one pass each, applying improving moves as found ---
static bool intraInsert(Sol& s) {
    bool any = false; vector<int> tmp; vector<ll> T; vector<double> C;
    for (int k = 0; k < m; k++) {
        if (!s.dirty[k]) continue;
        auto& q = s.q[k]; int L = q.size(); if (L < 2) continue;
        for (int a = 0; a < L; a++) {
            int j = q[a]; tmp.assign(q.begin(), q.end()); tmp.erase(tmp.begin() + a); prefix(k, tmp, T, C);
            for (int b = 0; b <= L - 1; b++) {
                if (b == a) continue;
                Cost z = insertCost(k, tmp, T, C, j, b, s.c[k].t);
                if (z.e < 1e299 && improves(s, k, z)) { tmp.insert(tmp.begin() + b, j); q = tmp; s.T += z.t - s.c[k].t; s.Esum += z.e - s.c[k].e; s.c[k] = z; any = true; break; }
            }
        }
    }
    return any;
}
static bool intraSwap(Sol& s) {
    bool any = false; vector<ll> T; vector<double> C;
    for (int k = 0; k < m; k++) {
        if (!s.dirty[k]) continue;
        auto& q = s.q[k]; int L = q.size(); if (L < 2) continue; prefix(k, q, T, C);
        for (int a = 0; a < L - 1; a++) for (int b = a + 1; b < L; b++) {
            ll t = a > 0 ? T[a - 1] : 0; double z = a > 0 ? C[a - 1] : 0; int prev = a > 0 ? q[a - 1] : -1; bool cut = false;
            for (int i = a; i < L; i++) { int x = (i == a) ? q[b] : (i == b) ? q[a] : q[i]; t += st(k, prev, x) + p[k][x]; if (t > d[x]) z += w[x] * (double)(t - d[x]); prev = x; if (cutT(z, s.c[k].t)) { cut = true; break; } }
            if (cut) continue;
            Cost c; c.t = z; c.e = (double)(t + clr(k, prev));
            if (improves(s, k, c)) { swap(q[a], q[b]); s.T += c.t - s.c[k].t; s.Esum += c.e - s.c[k].e; s.c[k] = c; any = true; prefix(k, q, T, C); }
        }
    }
    return any;
}
static bool blockMove(Sol& s) {
    bool any = false;
    for (int k = 0; k < m; k++) {
        if (!s.dirty[k]) continue;
        auto& q = s.q[k];
        for (int len = 2; len <= BLK; len++) {
            int L = q.size(); if (L < len + 1) continue;
            for (int a = 0; a + len <= (int)q.size(); a++) {
                L = q.size();
                vector<int> blk(q.begin() + a, q.begin() + a + len), rest; rest.reserve(L - len);
                for (int i = 0; i < L; i++) if (i < a || i >= a + len) rest.push_back(q[i]);
                vector<ll> T; vector<double> C; prefix(k, rest, T, C);
                for (int b = 0; b <= (int)rest.size(); b++) {
                    if (b == a) continue;
                    ll t = b > 0 ? T[b - 1] : 0; double z = b > 0 ? C[b - 1] : 0; int prev = b > 0 ? rest[b - 1] : -1; bool cut = false;
                    auto step = [&](int x) { t += st(k, prev, x) + p[k][x]; if (t > d[x]) z += w[x] * (double)(t - d[x]); prev = x; if (cutT(z, s.c[k].t)) cut = true; };
                    for (int x : blk) { if (cut) break; step(x); }
                    for (size_t i = b; i < rest.size() && !cut; i++) step(rest[i]);
                    if (cut) continue;
                    Cost c; c.t = z; c.e = (double)(t + clr(k, prev));
                    if (improves(s, k, c)) {
                        vector<int> nq(rest.begin(), rest.begin() + b); nq.insert(nq.end(), blk.begin(), blk.end()); nq.insert(nq.end(), rest.begin() + b, rest.end());
                        q = nq; s.T += c.t - s.c[k].t; s.Esum += c.e - s.c[k].e; s.c[k] = c; any = true; break;
                    }
                }
            }
        }
    }
    return any;
}
// move a job to another eligible machine; accepted if the two machines' total cost improves
static bool interInsert(Sol& s) {
    if (m < 2) return false;
    bool any = false; vector<vector<ll>> Ts(m); vector<vector<double>> Cs(m);
    for (int k = 0; k < m; k++) prefix(k, s.q[k], Ts[k], Cs[k]);
    for (int k = 0; k < m; k++) {
        for (int a = 0; a < (int)s.q[k].size(); a++) {
            auto& q = s.q[k]; int j = q[a];
            vector<int> rq = q; rq.erase(rq.begin() + a); Cost cr = seqCost(k, rq);
            double gain = s.c[k].t - cr.t;                     // tardiness saved on machine k
            bool moved = false;
            for (int k2 = 0; k2 < m && !moved; k2++) {
                if (k2 == k || !ok(j, k2) || !(s.dirty[k] || s.dirty[k2])) continue;
                for (int pos = 0; pos <= (int)s.q[k2].size(); pos++) {
                    Cost z = insertCost(k2, s.q[k2], Ts[k2], Cs[k2], j, pos, s.c[k2].t + gain);
                    if (z.e >= 1e299) continue;
                    Cost oldPair; oldPair.t = s.c[k].t + s.c[k2].t; oldPair.e = s.c[k].e + s.c[k2].e;
                    Cost newPair; newPair.t = cr.t + z.t; newPair.e = cr.e + z.e;
                    if (improves(s, k, cr, k2, &z)) {
                        s.q[k2].insert(s.q[k2].begin() + pos, j); q = rq;
                        s.T += newPair.t - oldPair.t; s.Esum += newPair.e - oldPair.e; s.c[k] = cr; s.c[k2] = z;
                        prefix(k, s.q[k], Ts[k], Cs[k]); prefix(k2, s.q[k2], Ts[k2], Cs[k2]); moved = true; any = true; s.dirty[k] = s.dirty[k2] = 1; break;
                    }
                }
            }
            if (moved) a--;                                      // the next job is now at position a
        }
    }
    return any;
}
static bool interSwap(Sol& s) {
    if (m < 2) return false;
    bool any = false;
    for (int k1 = 0; k1 < m; k1++) for (int k2 = k1 + 1; k2 < m; k2++) {
        if (!(s.dirty[k1] || s.dirty[k2])) continue;
        auto& q1 = s.q[k1]; auto& q2 = s.q[k2];
        for (int a = 0; a < (int)q1.size(); a++) {
            if (!ok(q1[a], k2)) continue;
            for (int b = 0; b < (int)q2.size(); b++) {
                if (!ok(q2[b], k1)) continue;
                swap(q1[a], q2[b]);
                Cost z1 = seqCost(k1, q1), z2 = seqCost(k2, q2);
                Cost o; o.t = s.c[k1].t + s.c[k2].t; o.e = s.c[k1].e + s.c[k2].e;
                Cost nw; nw.t = z1.t + z2.t; nw.e = z1.e + z2.e;
                if (improves(s, k1, z1, k2, &z2)) { s.T += nw.t - o.t; s.Esum += nw.e - o.e; s.c[k1] = z1; s.c[k2] = z2; any = true; s.dirty[k1] = s.dirty[k2] = 1; }
                else swap(q1[a], q2[b]);
            }
        }
    }
    return any;
}

// N6: move a whole run of consecutive same-class jobs (a batch) to another run boundary on its machine
static bool groupMove(Sol& s) {
    bool any = false;
    for (int k = 0; k < m; k++) {
        if (!s.dirty[k]) continue;
        auto& q = s.q[k];
        for (int a = 0; a < (int)q.size();) {
            int b = a; while (b < (int)q.size() && cls[q[b]] == cls[q[a]]) b++;          // run [a, b)
            vector<int> blk(q.begin() + a, q.begin() + b), rest; rest.reserve(q.size() - blk.size());
            for (int i = 0; i < (int)q.size(); i++) if (i < a || i >= b) rest.push_back(q[i]);
            vector<ll> T; vector<double> C; prefix(k, rest, T, C);
            bool moved = false;
            for (int pos = 0; pos <= (int)rest.size() && !moved; pos++) {
                if (pos == a) continue;
                if (pos > 0 && pos < (int)rest.size() && cls[rest[pos - 1]] == cls[rest[pos]]) continue;   // only between runs
                ll t = pos > 0 ? T[pos - 1] : 0; double z = pos > 0 ? C[pos - 1] : 0; int prev = pos > 0 ? rest[pos - 1] : -1; bool cut = false;
                auto step = [&](int x) { t += st(k, prev, x) + p[k][x]; if (t > d[x]) z += w[x] * (double)(t - d[x]); prev = x; if (cutT(z, s.c[k].t)) cut = true; };
                for (int x : blk) { if (cut) break; step(x); }
                for (size_t i = pos; i < rest.size() && !cut; i++) step(rest[i]);
                if (cut) continue;
                Cost c; c.t = z; c.e = (double)(t + clr(k, prev));
                if (improves(s, k, c)) {
                    vector<int> nq(rest.begin(), rest.begin() + pos); nq.insert(nq.end(), blk.begin(), blk.end()); nq.insert(nq.end(), rest.begin() + pos, rest.end());
                    q = nq; s.T += c.t - s.c[k].t; s.Esum += c.e - s.c[k].e; s.c[k] = c; any = true; moved = true;
                }
            }
            if (!moved) a = b; else a = 0;          // after a move, rescan the machine from the start
            if (moved) break;
        }
    }
    return any;
}
// N7: move a whole run to another eligible machine, next to a run of the same class or at a boundary
static bool groupInter(Sol& s) {
    if (m < 2) return false;
    bool any = false;
    for (int k = 0; k < m; k++) {
        auto& q = s.q[k];
        for (int a = 0; a < (int)q.size();) {
            int b = a; while (b < (int)q.size() && cls[q[b]] == cls[q[a]]) b++;
            vector<int> blk(q.begin() + a, q.begin() + b);
            vector<int> rq; for (int i = 0; i < (int)q.size(); i++) if (i < a || i >= b) rq.push_back(q[i]);
            Cost cr = seqCost(k, rq); bool moved = false;
            for (int k2 = 0; k2 < m && !moved; k2++) {
                if (k2 == k || !(s.dirty[k] || s.dirty[k2])) continue;
                bool elig = true; for (int x : blk) if (!ok(x, k2)) { elig = false; break; } if (!elig) continue;
                auto& q2 = s.q[k2];
                for (int pos = 0; pos <= (int)q2.size() && !moved; pos++) {
                    if (pos > 0 && pos < (int)q2.size() && cls[q2[pos - 1]] == cls[q2[pos]]) continue;
                    vector<int> nq2(q2.begin(), q2.begin() + pos); nq2.insert(nq2.end(), blk.begin(), blk.end()); nq2.insert(nq2.end(), q2.begin() + pos, q2.end());
                    Cost z = seqCost(k2, nq2);
                    if (improves(s, k, cr, k2, &z)) {
                        s.T += cr.t + z.t - s.c[k].t - s.c[k2].t; s.Esum += cr.e + z.e - s.c[k].e - s.c[k2].e;
                        q = rq; q2 = nq2; s.c[k] = cr; s.c[k2] = z; s.dirty[k] = s.dirty[k2] = 1; moved = true; any = true;
                    }
                }
            }
            a = moved ? a : b;
        }
    }
    return any;
}


// N8: reverse a segment q[a..b] on one machine (2-opt)
static bool intraReverse(Sol& s) {
    bool any = false; vector<ll> T; vector<double> C;
    for (int k = 0; k < m; k++) {
        if (!s.dirty[k]) continue;
        auto& q = s.q[k]; int L = q.size(); if (L < 3) continue; prefix(k, q, T, C);
        for (int a = 0; a < L - 2; a++) for (int b = a + 2; b < L; b++) {
            ll t = a > 0 ? T[a - 1] : 0; double z = a > 0 ? C[a - 1] : 0; int prev = a > 0 ? q[a - 1] : -1; bool cut = false;
            for (int i = a; i < L; i++) { int x = (i <= b) ? q[a + b - i] : q[i]; t += st(k, prev, x) + p[k][x]; if (t > d[x]) z += w[x] * (double)(t - d[x]); prev = x; if (cutT(z, s.c[k].t)) { cut = true; break; } }
            if (cut) continue;
            Cost c; c.t = z; c.e = (double)(t + clr(k, prev));
            if (improves(s, k, c)) { reverse(q.begin() + a, q.begin() + b + 1); s.T += c.t - s.c[k].t; s.Esum += c.e - s.c[k].e; s.c[k] = c; any = true; prefix(k, q, T, C); }
        }
    }
    return any;
}


// N9: re-sequence windows of DPW consecutive jobs exactly: dynamic programming over subsets of the window,
// with Pareto labels (completion time, tardiness so far) per (subset, last job); the rest of the machine is then evaluated as is.
static int DPW = 0, DPCAP = 8;
struct Lab { ll t; double z; int par; int job; };
static vector<Lab> pool_; static vector<int> fr_; static vector<unsigned char> frn_;
static bool windowDP(Sol& s) {
    bool any = false; vector<ll> T; vector<double> C;
    for (int k = 0; k < m; k++) {
        if (!s.dirty[k]) continue;
        auto& q = s.q[k]; int L = q.size(); int K = min(DPW, L); if (K < 3) continue;
        int step = max(1, K / 2);
        for (int a = 0; ; a = min(a + step, L - K)) {
            prefix(k, q, T, C);
            ll t0 = a > 0 ? T[a - 1] : 0; double z0 = a > 0 ? C[a - 1] : 0; int prev0 = a > 0 ? q[a - 1] : -1;
            double bt = s.c[k].t;
            int S1 = 1 << K; fr_.assign((size_t)S1 * K * DPCAP, -1); frn_.assign((size_t)S1 * K, 0); pool_.clear();
            auto add = [&](int mask, int li, ll t, double z, int par, int job) {
                size_t st_ = (size_t)mask * K + li; int cnt = frn_[st_]; int* F = &fr_[st_ * DPCAP];
                for (int i = 0; i < cnt; i++) { const Lab& o = pool_[F[i]]; if (o.t <= t && o.z <= z + EPS) return; }
                int w2 = 0; for (int i = 0; i < cnt; i++) { const Lab& o = pool_[F[i]]; if (!(t <= o.t && z <= o.z + EPS)) F[w2++] = F[i]; }
                cnt = w2;
                if (cnt == DPCAP) { int wi = 0; for (int i = 1; i < cnt; i++) if (pool_[F[i]].z > pool_[F[wi]].z) wi = i; F[wi] = F[--cnt]; }
                pool_.push_back({t, z, par, job}); F[cnt++] = pool_.size() - 1; frn_[st_] = cnt;
            };
            for (int i = 0; i < K; i++) { int j = q[a + i]; ll t = t0 + st(k, prev0, j) + p[k][j]; double z = z0 + (t > d[j] ? w[j] * (double)(t - d[j]) : 0); if (!cutT(z, bt)) add(1 << i, i, t, z, -1, j); }
            for (int mask = 1; mask < S1 - 1; mask++) for (int li = 0; li < K; li++) {
                if (!(mask >> li & 1)) continue; size_t st_ = (size_t)mask * K + li; int cnt = frn_[st_]; if (!cnt) continue;
                for (int c = 0; c < cnt; c++) {
                    int idx = fr_[st_ * DPCAP + c]; Lab lb = pool_[idx];
                    for (int ni = 0; ni < K; ni++) {
                        if (mask >> ni & 1) continue; int j = q[a + ni];
                        ll t = lb.t + st(k, lb.job, j) + p[k][j]; double z = lb.z + (t > d[j] ? w[j] * (double)(t - d[j]) : 0);
                        if (cutT(z, bt)) continue; add(mask | 1 << ni, ni, t, z, idx, j);
                    }
                }
            }
            int bestIdx = -1; Cost bestC;
            for (int li = 0; li < K; li++) {
                size_t st_ = (size_t)(S1 - 1) * K + li;
                for (int c = 0; c < frn_[st_]; c++) {
                    const Lab& lb = pool_[fr_[st_ * DPCAP + c]]; ll t = lb.t; double z = lb.z; int prev = lb.job; bool cut = false;
                    for (int i = a + K; i < L; i++) { int x = q[i]; t += st(k, prev, x) + p[k][x]; if (t > d[x]) z += w[x] * (double)(t - d[x]); prev = x; if (cutT(z, bt)) { cut = true; break; } }
                    if (cut) continue;
                    Cost cc; cc.t = z; cc.e = (double)(t + clr(k, prev));
                    if (improves(s, k, cc) && (bestIdx < 0 || lessC(cc, bestC) || (!lessC(bestC, cc) && cc.e < bestC.e - 0.5))) { bestIdx = fr_[st_ * DPCAP + c]; bestC = cc; }
                }
            }
            if (bestIdx >= 0) {
                vector<int> seg; for (int i = bestIdx; i >= 0; i = pool_[i].par) seg.push_back(pool_[i].job); reverse(seg.begin(), seg.end());
                for (int i = 0; i < K; i++) q[a + i] = seg[i];
                s.T += bestC.t - s.c[k].t; s.Esum += bestC.e - s.c[k].e; s.c[k] = bestC; any = true;
            }
            if (a == L - K) break;
        }
    }
    return any;
}

static int nbCount, VND = 0, POLISH = 0; static vector<int> NB;
static int FULLEND = 0;   // with candidate lists: at a local optimum, one pass of all moves of blocks of 1..FULLEND jobs; repeat if it improves
static void localSearch(Sol& s, double deadline, chrono::steady_clock::time_point t0) {
    vector<int> nb = NB; if (!VND) shuffle(nb.begin(), nb.end(), rng);
  for (;;) {
    size_t i = 0;
    while (i < nb.size()) {
        if (chrono::duration<double>(chrono::steady_clock::now() - t0).count() > deadline) return;
        bool imp = false;
        switch (nb[i]) { case 0: imp = FASTN ? blockFast(s, 1, 1) : intraInsert(s); break; case 1: imp = FASTN ? swapFast(s) : intraSwap(s); break; case 2: imp = FASTN ? blockFast(s, 2, BLK) : blockMove(s); break; case 3: imp = interInsert(s); break; case 4: imp = interSwap(s); break; case 5: imp = groupMove(s); break; case 6: imp = groupInter(s); break; case 7: imp = intraReverse(s); break; case 8: imp = windowDP(s); break; default: imp = blockFast(s, nb[i] - 100, nb[i] - 100); break; }
        if (imp) { if (!VND) shuffle(nb.begin(), nb.end(), rng); i = 0; } else i++;
    }
    if (!CAND || FULLEND <= 0 || chrono::duration<double>(chrono::steady_clock::now() - t0).count() > deadline) break;
    int keep = CAND; CAND = 0; bool imp = blockFast(s, 1, FULLEND); CAND = keep;
    if (!imp) break;
    if (!VND) shuffle(nb.begin(), nb.end(), rng);
  }
    fill(s.dirty.begin(), s.dirty.end(), 0);
}
static void randomMoves(Sol& s, int cnt) {
    for (int r = 0; r < cnt; r++) {
        int k; do { k = rng() % m; } while (s.q[k].empty());
        int a = rng() % s.q[k].size(); int j = s.q[k][a]; s.q[k].erase(s.q[k].begin() + a); s.dirty[k] = 1;
        int k2; do { k2 = rng() % m; } while (!ok(j, k2));
        int b = rng() % (s.q[k2].size() + 1); s.q[k2].insert(s.q[k2].begin() + b, j); s.dirty[k2] = 1;
    }
    evalAll(s);
}

static void doubleBridge(Sol& s, int cnt) {
    for (int r = 0; r < cnt; r++) {
        int k; do { k = rng() % m; } while (s.q[k].size() < 3);
        auto& q = s.q[k]; int L = q.size();
        int l1 = 1 + rng() % min(12, L - 2), l2 = 1 + rng() % min(12, L - 1 - l1); int a = rng() % (L - l1 - l2 + 1);
        rotate(q.begin() + a, q.begin() + a + l1, q.begin() + a + l1 + l2); s.dirty[k] = 1;   // B C -> C B
    }
    evalAll(s);
}
static int PLATE = 0, SIDE = 0, MS = 0;
static void reinsert(Sol& s, const vector<int>& removed);
static void perturb(Sol& s, int dsz) {
    vector<int> removed; int total = 0; for (auto& q : s.q) total += q.size(); dsz = min(dsz, total);
    vector<int> late; for (int k = 0; k < m; k++) if (s.c[k].t > EPS && !s.q[k].empty()) late.push_back(k);
    int focus = (m > 1 && !late.empty() && (rng() & 1)) ? late[rng() % late.size()] : -1;
    if (PLATE && (rng() & 1)) {           // remove some late jobs with positive weight first
        vector<pair<int,int>> lt;
        for (int k = 0; k < m; k++) { ll t = 0; int prev = -1; for (int i = 0; i < (int)s.q[k].size(); i++) { int j = s.q[k][i]; t += st(k, prev, j) + p[k][j]; if (t > d[j] && w[j] > 0) lt.push_back({k, j}); prev = j; } }
        shuffle(lt.begin(), lt.end(), rng);
        for (int r = 0; r < (int)lt.size() && (int)removed.size() < (dsz + 1) / 2; r++) { auto& q = s.q[lt[r].first]; q.erase(find(q.begin(), q.end(), lt[r].second)); removed.push_back(lt[r].second); s.dirty[lt[r].first] = 1; }
    }
    for (int r = (int)removed.size(); r < dsz; r++) {
        int k;
        if (focus >= 0 && !s.q[focus].empty()) k = focus; else { do { k = rng() % m; } while (s.q[k].empty()); }
        int a = rng() % s.q[k].size(); removed.push_back(s.q[k][a]); s.q[k].erase(s.q[k].begin() + a); s.dirty[k] = 1;
    }
    evalAll(s); reinsert(s, removed);
}
// greedy best insertion of the given jobs, in order
static void reinsert(Sol& s, const vector<int>& removed) {
    vector<vector<ll>> Ts(m); vector<vector<double>> Cs(m);
    for (int k = 0; k < m; k++) prefix(k, s.q[k], Ts[k], Cs[k]);
    for (int j : removed) {
        int bk = -1, bp = -1; Cost bestInc; bestInc.t = 1e300; bestInc.e = 1e300;
        for (int k = 0; k < m; k++) {
            if (!ok(j, k)) continue;
            for (int pos = 0; pos <= (int)s.q[k].size(); pos++) {
                Cost z = insertCost(k, s.q[k], Ts[k], Cs[k], j, pos, s.c[k].t + bestInc.t);
                if (z.e >= 1e299) continue;
                Cost inc; inc.t = z.t - s.c[k].t; inc.e = z.e - s.c[k].e;
                if (bk < 0 || lessC(inc, bestInc)) { bestInc = inc; bk = k; bp = pos; }
            }
        }
        if (bk < 0) { for (int k = 0; k < m; k++) if (ok(j, k)) { bk = k; bp = s.q[k].size(); break; } }
        s.q[bk].insert(s.q[bk].begin() + bp, j); s.c[bk] = seqCost(bk, s.q[bk]); prefix(bk, s.q[bk], Ts[bk], Cs[bk]); s.dirty[bk] = 1;
    }
    evalAll(s);
}

// randomized insertion: all jobs in random order, each at its best position
static void construct(Sol& s) {
    for (auto& q : s.q) q.clear(); fill(s.dirty.begin(), s.dirty.end(), 1); evalAll(s);
    vector<int> all(n); iota(all.begin(), all.end(), 0); shuffle(all.begin(), all.end(), rng); reinsert(s, all);
}
int main(int argc, char** argv) {
    if (argc < 5) { fprintf(stderr, "usage: ils2 time_limit seed destroy temp_factor [max_iterations]\n"); return 1; }
    double tlim = atof(argv[1]); rng.seed(strtoull(argv[2], 0, 10)); int dsz0 = atoi(argv[3]); double tf0 = atof(argv[4]); int dsz = dsz0;
    long long maxit = argc > 5 && atoll(argv[5]) > 0 ? atoll(argv[5]) : LLONG_MAX;
    long long restartAfter = argc > 6 ? atoll(argv[6]) : 0;
    int pmode = argc > 7 ? atoi(argv[7]) : 0;
    if (scanf("%d %d %d %d", &n, &m, &M, &lex) != 4) return 2;
    w.resize(n); d.resize(n); cls.resize(n);
    for (auto& x : w) if (scanf("%lf", &x) != 1) return 2;
    for (auto& x : d) if (scanf("%lld", &x) != 1) return 2;
    for (auto& x : cls) if (scanf("%d", &x) != 1) return 2;
    p.assign(m, vector<ll>(n)); for (int k = 0; k < m; k++) for (int j = 0; j < n; j++) if (scanf("%lld", &p[k][j]) != 1) return 2;
    if (scanf("%d", &shared_) != 1) return 2;
    int blocks = shared_ ? 1 : m; S.assign(blocks, vector<ll>((size_t)(M + 1) * (M + 1)));
    for (int b = 0; b < blocks; b++) for (auto& x : S[b]) if (scanf("%lld", &x) != 1) return 2;
    Sol cur; cur.q.assign(m, {}); cur.c.assign(m, Cost()); cur.dirty.assign(m, 1);
    for (int k = 0; k < m; k++) { int L; if (scanf("%d", &L) != 1) return 2; cur.q[k].resize(L); for (int i = 0; i < L; i++) if (scanf("%d", &cur.q[k][i]) != 1) return 2; }
    if (getenv("BLK")) BLK = atoi(getenv("BLK")); if (getenv("FASTN")) FASTN = atoi(getenv("FASTN")); if (getenv("CHECK")) CHECK = atoi(getenv("CHECK")); if (getenv("CAND")) CAND = atoi(getenv("CAND")); if (getenv("VND")) VND = atoi(getenv("VND")); if (getenv("POLISH")) POLISH = atoi(getenv("POLISH")); if (getenv("PLATE")) PLATE = atoi(getenv("PLATE")); if (getenv("SIDE")) SIDE = atoi(getenv("SIDE")); if (getenv("MS")) MS = atoi(getenv("MS")); if (getenv("FULLEND")) FULLEND = atoi(getenv("FULLEND")); if (getenv("FBREAK")) FBREAK = atoi(getenv("FBREAK")); if (getenv("CANDMIN")) CANDMIN = atoi(getenv("CANDMIN")); if (getenv("REV")) REV = atoi(getenv("REV"));
    if (getenv("RANDSTART") && atoi(getenv("RANDSTART"))) for (auto& q : cur.q) shuffle(q.begin(), q.end(), rng);
    if (CAND && (!shared_ || M != n)) CAND = 0; if (CAND) buildCand();
    NB = m < 2 ? vector<int>{0, 1, 2} : vector<int>{0, 1, 2, 3, 4};
    if (REV) NB.push_back(7);
    if (getenv("SEPBLK") && atoi(getenv("SEPBLK"))) { NB.erase(find(NB.begin(), NB.end(), 2)); for (int l = 2; l <= BLK; l++) NB.push_back(100 + l); }
    if (getenv("DPW")) DPW = atoi(getenv("DPW")); if (getenv("DPCAP")) DPCAP = atoi(getenv("DPCAP")); if (DPW > 2) NB.push_back(8);
    if (M < n) { NB.push_back(5); if (m > 1) NB.push_back(6); }      // batch moves only when jobs share setup classes
    // ALT=1: alternate two modes. Mode 0 (the earlier search): blocks of up to 3 jobs, all moves, temperature ALTTF,
    // destroy ALTD, restart from the best after ALTR iterations without improvement. Mode 1: the settings above
    // (BLK, SEPBLK, CAND, temperature tf, destroy dsz), restart from a randomized insertion after restart_after iterations.
    int ALT = getenv("ALT") ? atoi(getenv("ALT")) : 0; double ALTTF = getenv("ALTTF") ? atof(getenv("ALTTF")) : 0.5;
    int ALTD = getenv("ALTD") ? atoi(getenv("ALTD")) : 6; long long ALTR = getenv("ALTR") ? atoll(getenv("ALTR")) : 300;
    vector<int> NB_A = NB, NB_B; for (int x : NB) if (x < 100 && x != 7 && x != 8) NB_B.push_back(x);
    if (find(NB_B.begin(), NB_B.end(), 2) == NB_B.end()) NB_B.insert(NB_B.begin() + 2, 2);
    int BLK_A = BLK, CAND_A = CAND, mode = 1;
    auto setMode = [&](int md) { mode = md; if (md) { NB = NB_A; BLK = BLK_A; CAND = CAND_A; } else { NB = NB_B; BLK = 3; CAND = 0; } };
    if (ALT) setMode(0);
    long long LEARN = getenv("LEARN") ? atoll(getenv("LEARN")) : 300; int CAND_keep = CAND;
    if (getenv("FILT")) FILT = atoi(getenv("FILT")); if (getenv("FILTOR")) FILTOR = atoi(getenv("FILTOR"));
    if (FILT > 0 && (!shared_ || M != n)) FILT = 0;               // the filter, like the candidate lists, is for job-specific setups only
    if (FILT > 0) { learning = 1; if (!FILTOR) CAND_keep = CAND; CAND = 0; CAND_A = 0; }
    auto t0 = chrono::steady_clock::now(); auto el = [&]() { return chrono::duration<double>(chrono::steady_clock::now() - t0).count(); };
    evalAll(cur); Sol seed = cur; localSearch(cur, tlim, t0); seed.dirty.assign(m, 0);
    if (better(seed, cur)) cur = seed;
    Sol best = cur; double tbest = el(); long long it = 0, sinceBest = 0, sinceCur = 0, starts = 1;
    uniform_real_distribution<double> U(0, 1);
    while (el() < tlim && it < maxit && (best.T > EPS || lex)) {
        Sol cand = cur; int dsz = (ALT && !mode) ? ALTD : dsz0; double tf = (ALT && !mode) ? ALTTF : tf0;
        if (pmode == 3) doubleBridge(cand, max(1, dsz / 3)); else if (pmode == 4) { if (it & 1) doubleBridge(cand, max(1, dsz / 3)); else perturb(cand, dsz); }
        else if (pmode == 0 || (pmode == 2 && (it & 1))) perturb(cand, dsz); else randomMoves(cand, max(2, dsz / 2));
        localSearch(cand, tlim, t0); it++; sinceBest++;
        if (learning && it >= LEARN) { finishLearning(BLK_A); if (FILTOR) { CAND = CAND_keep; CAND_A = CAND_keep; } if (getenv("STATS")) { fprintf(stderr, "thresholds:"); for (auto x : thrDs) fprintf(stderr, " %lld", x == LLONG_MAX ? -1 : x); fprintf(stderr, "\n"); } }
        double T = max(tf * cur.T / 100.0, 1e-9);
        sinceCur++;
        if (better(cand, cur)) sinceCur = 0;
        if (better(cand, cur) || (SIDE && !better(cur, cand)) || (cand.T > cur.T + EPS && U(rng) < exp(-(cand.T - cur.T) / T))) cur = cand;
        if (better(cur, best)) {
            if (POLISH > 2) {                    // intensify on a new best: exact re-sequencing of windows, then local search, until neither improves
                int keep = DPW; DPW = POLISH;
                for (int rep = 0; rep < 20 && el() < tlim; rep++) { fill(cur.dirty.begin(), cur.dirty.end(), 1); if (!windowDP(cur)) break; fill(cur.dirty.begin(), cur.dirty.end(), 1); localSearch(cur, tlim, t0); }
                DPW = keep; fill(cur.dirty.begin(), cur.dirty.end(), 0);
            }
            best = cur; tbest = el(); sinceBest = 0;
        }
        if (ALT) {
            if (mode == 0 && sinceBest >= ALTR) { setMode(1); construct(cur); }
            else if (mode == 1 && sinceCur >= restartAfter) { setMode(0); cur = best; perturb(cur, 3 * ALTD); }
            else goto noRestart;
            localSearch(cur, tlim, t0); sinceCur = 0; sinceBest = 0; starts++;
            if (better(cur, best)) { best = cur; tbest = el(); }
        } else if (MS && restartAfter > 0 && sinceCur >= restartAfter) {        // multi-start: a new randomized insertion solution (MS=2: every other restart from the best)
            if (MS == 2 && (starts & 1)) { cur = best; perturb(cur, dsz * 3); } else construct(cur);
            localSearch(cur, tlim, t0); sinceCur = 0; starts++;
            if (better(cur, best)) { best = cur; tbest = el(); sinceBest = 0; }
        } else if (!MS && restartAfter > 0 && sinceBest >= restartAfter) { cur = best; perturb(cur, dsz * 3); localSearch(cur, tlim, t0); sinceBest = 0; }
      noRestart:
        if (!lex && best.T <= EPS) break;
    }
    if (getenv("STATS")) fprintf(stderr, "builds %lld evals %lld starts %lld\n", Fast::nb, Fast::ne, starts);
    printf("%.6f %.0f %lld %.4f\n", best.T, cmax(best), it, tbest);
    for (int k = 0; k < m; k++) { printf("%zu", best.q[k].size()); for (int j : best.q[k]) printf(" %d", j); printf("\n"); }
    return 0;
}
