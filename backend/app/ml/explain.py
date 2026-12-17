import numpy as np


def permutation_contributions(model, reference, vector, target, seed, rounds=16):
    """Interventional Shapley approximation in model-score units."""
    rng = np.random.default_rng(seed)
    uses = np.flatnonzero(np.any(reference != vector, axis=0))
    if not len(uses):
        return float(model.predict_proba(reference)[:, target].mean()), np.zeros(len(vector))
    paths = []
    for _ in range(rounds):
        order = rng.permutation(uses)
        path = np.broadcast_to(reference, (len(order) + 1, *reference.shape)).copy()
        for step, feature in enumerate(order, 1):
            path[step:, :, feature] = vector[feature]
        paths.append((order, path))
    matrix = np.concatenate([path.reshape(-1, len(vector)) for _, path in paths])
    means = model.predict_proba(matrix)[:, target].reshape(rounds, len(uses) + 1, len(reference)).mean(axis=2)
    contribution = np.zeros(len(vector))
    for (order, _), values in zip(paths, means, strict=True):
        contribution[order] += np.diff(values) / rounds
    return float(means[0, 0]), contribution
