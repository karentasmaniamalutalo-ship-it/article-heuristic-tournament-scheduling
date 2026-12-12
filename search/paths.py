"""Where the search, its inputs, and the public instances are. Override with environment variables."""
import os
HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)                                              # the research package (engine, rules, readers)
BIN = os.environ.get("ILS_BIN", os.path.join(HERE, "ils"))             # compiled search: g++ -O3 -march=native -std=c++17 -o ils ils.cpp
INPUTS = os.environ.get("SEARCH_INPUTS", os.path.join(HERE, "inputs"))   # generated inputs of the search
RESULTS = os.path.join(HERE, "results")
CICIRELLO_DIR = os.environ.get("CICIRELLO_DIR", os.path.join(PKG, "data", "wtsds"))          # wt_sds_<k>.instance
IPSDSDD_DIR = os.environ.get("IPSDSDD_DIR", os.path.join(PKG, "data", "ipsdsdd"))            # EXT00 instance files
MOSER_DIR = os.environ.get("MOSER_DIR", os.path.join(PKG, "data", "moser", "real-life"))     # <name>.inst

# The final setting of the search (Section IV-E of the article). Each can be overridden in the environment.
FINAL = {"BLK": "15", "SEPBLK": "1", "MS": "1", "FILT": "95", "ILS_ARGS": "8 0 0 400 0"}
for _k, _v in FINAL.items():
    os.environ.setdefault(_k, _v)
