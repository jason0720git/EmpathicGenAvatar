import json

from policy import guard, out

guard()
trials = []
for file, condition, metric, count in [
    ("metrics", "STEER Korean", "rotation components and expression RMS", 36),
    (
        "observed",
        "published panels or Ditto",
        "P95-P05 and paired Pearson r if available",
        46,
    ),
]:
    evidence = json.loads((out / f"{file}.json").read_bytes())
    if len(evidence) != count:
        raise ValueError("Incomplete evidence")
    for k, r in evidence.items():
        trials.append(
            {
                "id": file + "_" + k,
                "condition": condition,
                "metric": metric,
                "result": r,
                "evidence": file + ".json",
            }
        )
record = {
    "project": "genava-video",
    "cycle": 2,
    "question": "Can separate controls preserve unrelated facial action?",
    "baseline": "Ditto face01, matched STEER still/contact/neutral",
    "failure": "reversed response, jaw interference or missing comparable output",
    "split": "12 common, 24 contextual. Author videos observational only.",
    "criteria": "human AU annotations only for accuracy. CK+ table 2 hypotheses.",
    "alternatives": ["STEER", "FactorPortrait", "EmbodiedHead"],
    "controls": "fixed speaker, seed, partner, remove posthoc yaw",
    "trials": trials,
    "corrected": "separated fixed yaw from learned motion",
    "lost": "avert sign unstable without offset",
    "unverified": "human accuracy, same identity video, streaming",
    "decision": "hold",
    "papers": ["2607.23840", "2512.11645", "2604.17211", "10.1109/CVPRW.2010.5543262"],
    "wiki": "GenAva-Video face02",
    "next": "independent human AU timing and eye target tests",
}
(out / "verdict.json").write_text(json.dumps(record))
