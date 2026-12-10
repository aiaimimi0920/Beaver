"""Terminate the stylized cheek/chin skin at its own open boundary."""

from source_mouth_templates import replace_once


def configure_single_rim(calibration):
    # The opening-sweep fitter otherwise leaves room for a return strip
    # which this recipe does not build.
    calibration.update(
        ear_post_return_width_m=0.0,
        ear_post_lower_return_width_m=0.0,
        ear_post_return_depth_m=0.0,
        rear_return_enabled=False,
    )


def adapt_single_rim(source):
    return replace_once(
        source,
        '        from ear_return import add_final_return\n'
        '        report["ear_post_return"] = add_final_return(members[0].data)',
        '        report["ear_post_return"] = {"added_faces": 0, "return_rows": 0,\n'
        '                                     "open_back": True,\n'
        '                                     "boundary": "single_layer_skin_termination"}',
    )
