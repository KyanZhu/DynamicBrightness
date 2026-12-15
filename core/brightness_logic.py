def clamp(value, minimum, maximum):
    return max(minimum, min(maximum, value))


def compute_target_brightness(screen_val, min_brightness, max_brightness):
    normalized_screen = clamp(screen_val, 0, 255) / 255.0
    target = max_brightness - normalized_screen * (max_brightness - min_brightness)
    return clamp(target, 0, 100)


def apply_learned_preference(base_target, learned_offset):
    return clamp(base_target + learned_offset, 0, 100)


def compute_next_brightness(current_brightness, target_brightness, threshold, sensitivity):
    diff = target_brightness - current_brightness
    # A requested zero must reach the hardware even inside the noise threshold.
    if diff == 0 or (target_brightness != 0 and abs(diff) <= threshold):
        return current_brightness

    step_ratio = clamp(0.2 * sensitivity, 0.01, 1.0)
    step = diff * step_ratio

    if abs(step) < 1:
        step = 1 if diff > 0 else -1

    next_brightness = current_brightness + step
    return clamp(next_brightness, 0, 100)
