# fishid/helpers.py
def format_time(seconds: int) -> str:
    """Formate un temps en secondes en HH:MM:SS ou MM:SS."""
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"

def get_color_for_class(class_name):
    if class_name == "Inconnu":
        return (0, 0, 255)       # rouge
    if class_name == "?":
        return (128, 128, 128)   # gris
    if class_name == "Incertain":
        return (0, 165, 255)     # orange
    hash_val = hash(class_name) % 0xFFFFFF
    r = (hash_val >> 16) & 0xFF
    g = (hash_val >> 8) & 0xFF
    b = hash_val & 0xFF
    if r + g + b < 800:
        r = min(255, r + 100)
        g = min(255, g + 100)
        b = min(255, b + 100)
    return (r, g, b)