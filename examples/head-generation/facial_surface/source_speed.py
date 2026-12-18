"""Opt-in derived-source fast path; immutable checkpoint and output math stay intact."""


def skip_zero_weight_sections(source):
    old_sections = """    sections = []
    for height, points in C["cross_sections"]:
        section_x = q * points[-1][0]
        sections.append((height, curve(section_x, 1, points)))
"""
    old_base = "    base = curve(v, 1, sections) * (1 - blend) + consistent * blend"
    if source.count(old_sections) != 1 or source.count(old_base) != 1:
        raise ValueError("Inherited base-depth fast-path contract changed")
    source = source.replace(old_sections, "", 1)
    new = """    if blend == 1:
        base = consistent
    else:
        sections = []
        for height, points in C["cross_sections"]:
            section_x = q * points[-1][0]
            sections.append((height, curve(section_x, 1, points)))
        base = curve(v, 1, sections) * (1 - blend) + consistent * blend"""
    return source.replace(old_base, new, 1)


def install_reviewed_depth(face, once):
    """Share one evaluated basis only within a single reviewed skin sample.

    The atlas takes two depths per texel. Neither the inherited surface nor
    its fitted shift depends on the orbital weight. Keep the exact evaluation
    order of the two sums, and never cache across calibration or pose changes.
    """
    face = once(face, "def base_depth(x, y):", "def inherited_base_depth(x, y):")
    face = once(face, "def rim_depth(x, y):", "def inherited_rim_depth(x, y):")
    wrappers = """def base_depth(x, y):
    return inherited_base_depth(x, y) + base_delta(x, y, C, curve, DATA)


def rim_depth(x, y, check_support=True, *, sample=None):
    if sample is None:
        sample = inherited_base_depth(x, y), base_delta(x, y, C, curve, DATA), inherited_rim_depth(x, y)
    inherited, move, old = sample
    move += DATA['parameters']['orbit_shallowing'] * (inherited - old)
    move += rim_slope_delta(x, C, DATA)
    if check_support and abs(move) > REVIEWED_BOUND:
        raise ValueError('Actual rim/support call exceeds reviewed displacement bound')
    return old + move


def depth(x, y):
    inherited = inherited_base_depth(x, y)
    delta = base_delta(x, y, C, curve, DATA)
    old_rim = inherited_rim_depth(x, y)
    raw = inherited + delta"""
    face = once(face, "def depth(x, y):\n    raw = base_depth(x, y)", wrappers)
    return once(
        face,
        "    return raw + (rim_depth(x, y) - raw) * weight",
        "    fitted_rim = rim_depth(x, y, False, sample=(inherited, delta, old_rim))\n"
        "    result = raw + (fitted_rim - raw) * weight\n"
        "    original = inherited + (old_rim - inherited) * weight\n"
        "    if abs(result - original) > REVIEWED_BOUND:\n"
        "        raise ValueError('Actual depth call exceeds reviewed displacement bound')\n"
        "    return result",
    )
