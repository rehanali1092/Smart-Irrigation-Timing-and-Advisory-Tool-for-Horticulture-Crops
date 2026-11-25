from app.ml.calibration import CONFIG


def moisture_threshold(fit, depletion_fraction):
    return fit.fc - (fit.fc - fit.wp) * depletion_fraction


def persistent_residual(actual, predicted):
    consecutive = 0
    for observed, expected in zip(actual, predicted, strict=True):
        if abs(observed - expected) > CONFIG["residual_limit"]:
            consecutive += 1
            if consecutive >= CONFIG["consecutive_days"]:
                return True
        else:
            consecutive = 0
    return False
