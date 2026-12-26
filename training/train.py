"""Trains the small model that judges requirements written as sentences. It learns when to overrule the rules in tailor/matching.py.

Run: python -m training.train
It learns from the "train" people in skills.txt and from posts.csv: 130 requirements from real job posts, kept as numbers only, since the
words belong to the companies that wrote them.
"""
import csv
import json
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import GroupKFold

from tailor.matching import SIGNALS, VERDICTS, is_sentence, resume_text, rules, signals
from training.score import skills

HERE = Path(__file__).parent


def rows():
    for person, cv, asked, label in skills("train"):
        if is_sentence(asked):
            text = resume_text(cv)
            yield person, label, signals(text, asked, rules(text, asked)[0])
    for person, label, *x in csv.reader((HERE / "posts.csv").open(encoding="utf-8")):
        yield person, label, [float(v) for v in x]


def show(name, y, said):
    yes = said == "yes"
    print(f"{name:<8} right {accuracy_score(y, said):.1%}   balanced {f1_score(y, said, average='macro'):.3f}   "
          f"a yes is right {np.mean(y[yes] == 'yes'):.0%}   yeses found {np.mean(said[y == 'yes'] == 'yes'):.0%}")


if __name__ == "__main__":
    people, y, X = (np.array(c) for c in zip(*rows()))
    middle, spread = X.mean(0), np.where(X.std(0) > 0, X.std(0), 1)
    Z = (X - middle) / spread
    new = lambda: LogisticRegression(alpha=1, max_iter=2000)
    print(len(y), "requirements:", dict(Counter(y.tolist())), "\nEach person judged by a model that never saw them:")
    said = np.empty(len(y), dtype=y.dtype)
    for a, b in GroupKFold(10).split(Z, y, people):
        said[b] = new().fit(Z[a], y[a]).predict(Z[b])
    show("rules", y, np.where(X[:, -2] == 1, "yes", np.where(X[:, -1] == 1, "part", "no")))
    show("trained", y, said)
    model = new().fit(Z, y)
    weights = model.coef_ / spread  # so the app can use the signals as they are
    base = model.intercept_ - weights @ middle
    out = {v: {"base": round(float(base[i]), 4), "weights": [round(float(w), 4) for w in weights[i]]} for i, v in enumerate(model.classes_)}
    assert set(out) == set(VERDICTS)
    (HERE.parent / "tailor" / "model.json").write_text(json.dumps({"signals": SIGNALS, **out}, indent=1) + "\n", "utf-8", newline="\n")
