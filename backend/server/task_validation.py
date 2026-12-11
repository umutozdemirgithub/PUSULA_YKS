"""Task label validation shared across legacy and v1 APIs."""
def validate_task_text(value: str) -> str:
    if len(value.strip()) < 2:
        raise ValueError('Görev başlığı ve ders adı en az iki görünür karakter içermeli.')
    # Do not rewrite valid historical strings: receipt fingerprints depend on exact values.
    return value
