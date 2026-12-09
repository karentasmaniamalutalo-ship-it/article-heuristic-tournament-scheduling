import json, os
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
def sbr_name():
    return json.load(open(os.path.join(R, "single_best_rule.json")))
