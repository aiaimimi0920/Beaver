"""Local controls for the coupled lower-lip / chin fan, in the moving donor chart."""


def chin_fan_controls(points, source, inside, rim, side):
    """Resample the original atlas, encoded lighting and speech, not the slot's old data."""
    import numpy as np

    # Local indices only: walk order of the interior followed by its oriented rim.
    # Each triple is the source half-cell under the new rest pose. The spare at
    # slot 23 now lives on the outer cheek and must use a donor from that side.
    chart = np.r_[inside, rim]
    donors = chart[
        np.array(
            [
                [14, 0, 35],
                [1, 8, 6],
                [2, 1, 6],
                [3, 2, 23],
                [5, 4, 23],
                [2, 6, 5],
                [1, 8, 6],
                [7, 9, 24],
                [24, 8, 7],
                [28, 9, 10],
                [10, 30, 28],
                [11, 12, 56],
                [12, 13, 55],
                [6, 25, 13],
                [14, 0, 35],
                [21, 22, 15],
                [15, 16, 17],
                [17, 18, 15],
                [19, 18, 40],
                [40, 41, 19],
                [41, 42, 20],
                [15, 18, 21],
                [22, 32, 31],
                [15, 18, 21],
                [27, 24, 9],
                [8, 26, 25],
                [8, 24, 26],
                [27, 28, 50],
                [10, 30, 28],
                [50, 29, 27],
                [30, 31, 48],
                [22, 32, 31],
                [22, 21, 32],
            ]
        )
    ]
    if not set(map(frozenset, donors)) <= set(map(frozenset, source)):
        raise ValueError("Missing chin fan donor diagonal")
    # Paired position / velocity handles fitted over the opening, not an
    # absolute rest mesh. First two barycentrics, normal offset in the oblique
    # chart (mm), then the residual speech vector (mm) for positive X.
    control = np.array(
        [
            [0.005076, 0.952065, -0.132511, -0.059040, -0.018218, -0.004809],
            [0.924550, 0.069716, 0.089015, -0.066764, 0.050271, 0.018485],
            [0.598129, 0.314539, -0.056254, -0.000519, -0.180416, 0.026989],
            [0.112352, 0.735456, -0.006047, 0.022017, -0.019079, 0.048138],
            [0.373725, 0.588046, 0.071451, 0.025335, 0.023241, -0.011514],
            [0.047326, 0.174243, 0.098094, 0.007993, 0.093132, -0.087959],
            [0.065396, 0.109570, 0.068695, -0.063975, 0.063137, -0.049557],
            [0.938288, 0.054039, -0.068001, -0.075532, 0.046059, -0.132623],
            [0.026801, 0.865163, -0.005667, -0.044702, -0.087612, 0.046766],
            [0.164039, 0.798317, -0.026776, -0.077851, 0.024239, -0.071800],
            [0.809246, 0.189678, 0.038084, -0.076209, 0.085730, 0.013853],
            [0.906209, 0.058104, 0.012367, -0.022359, 0.011617, -0.022513],
            [0.952859, 0.014278, 0.038511, -0.037185, 0.014046, -0.030232],
            [0.007562, 0.049643, 0.047803, -0.046566, 0.051192, -0.059345],
            [0.998073, 0.001215, 0.133283, 0.057743, 0.003389, 0.006836],
            [0.065787, 0.155029, 0.021071, -0.164947, -0.079845, 0.078709],
            [0.452186, 0.271772, 0.122014, -0.061105, 0.055469, -0.166071],
            [0.547697, 0.362240, 0.074161, -0.024019, 0.035390, -0.098007],
            [0.081965, 0.348460, 0.133800, -0.018208, -0.023499, 0.021483],
            [0.071757, 0.007264, 0.037454, -0.180032, -0.066283, -0.035607],
            [0.037186, 0.082267, -0.042489, -0.038979, 0.066922, -0.156646],
            [0.052126, 0.010527, 0.074528, -0.037677, -0.087410, 0.029451],
            [0.891746, 0.008621, 0.090711, 0.056889, -0.004459, 0.010888],
            [0.129353, 0.637390, 0.135403, -0.041283, -0.085902, 0.161607],
            [0.181697, 0.739849, 0.018535, 0.036588, 0.134692, -0.124733],
            [0.073461, 0.028331, 0.037015, -0.024004, 0.072164, -0.095246],
            [0.006682, 0.165825, 0.019016, 0.105022, 0.112800, -0.108613],
            [0.776249, 0.215513, -0.007659, 0.049033, -0.003564, -0.112563],
            [0.002673, 0.006858, 0.010398, -0.023857, 0.032095, -0.017472],
            [0.105659, 0.652645, 0.039199, -0.067429, 0.001121, -0.026745],
            [0.979614, 0.002867, -0.025612, -0.014740, -0.004649, -0.014883],
            [0.013333, 0.004829, 0.028970, -0.018211, -0.029231, 0.107422],
            [0.014159, 0.009688, 0.050533, -0.023030, 0.016782, -0.026602],
        ]
    )
    weights = np.column_stack((control[:, :2], 1 - control[:, :2].sum(1)))
    rest = np.einsum("ij,ijk->ik", weights, points[donors])
    rest += control[:, 2:3] * [0, -0.8, -0.6]
    travel = control[:, 3:] * [side, 1, 1]

    def speech(coords, motion, target, get_delta):
        # In the oblique chart each moving triangle has a quadratic signed
        # area. Positive Bernstein controls certify the entire opening, not
        # only the two morph keys. Read the rim from its unmodified samples.
        result = motion + travel / 1000
        pos = np.concatenate((coords.astype(float) * 1000, points[rim]))
        move = np.vstack((result, [get_delta(i) for i in rim])) * 1000
        slots = {i: j for j, i in enumerate(chart)}
        faces = np.array([[slots[i] for i in tri] for tri in target])
        plane = np.array([[1, 0, 0], [0, -0.6, 0.8]]).T
        a, middle, b = [
            np.linalg.det(np.diff(((pos + t * move) @ plane)[faces], axis=1))
            for t in (0, 0.5, 1)
        ]
        if np.min([a, 2 * middle - 0.5 * (a + b), b]) <= 0.1:
            raise ValueError("Inverted chin fan during speech")
        return result

    return rest, donors, weights, speech
