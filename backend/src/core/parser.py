import struct

def decode_sjis(data: bytes, start: int, length: int) -> str:
    """Extract and decode a specific length of bytes from shift_jis byte array."""
    try:
        # Some JRA-VAN records pad with spaces or null bytes
        return data[start:start+length].decode('shift_jis', errors='replace').strip()
    except Exception:
        return ""

def parse_ra(data_bytes: bytes) -> dict:
    """Parse RA (Race Detail) record."""
    # Data length is approx 1300+ bytes for RA. Indices below follow 
    # the JV-Link Shift-JIS Fixed Length string specification.
    year = decode_sjis(data_bytes, 11, 4)
    month = decode_sjis(data_bytes, 15, 2)
    day = decode_sjis(data_bytes, 17, 2)
    course_code = decode_sjis(data_bytes, 23, 2)
    race_num = decode_sjis(data_bytes, 29, 2)
    distance = decode_sjis(data_bytes, 37, 4)
    track_code = decode_sjis(data_bytes, 35, 2)
    
    return {
        "race_id": f"{year}{month}{day}{course_code}{race_num}",
        "date": f"{year}-{month}-{day}",
        "course": course_code,
        "distance": int(distance) if distance.isdigit() else 0,
        "surface": track_code,
    }

def parse_se(data_bytes: bytes) -> dict:
    """Parse SE (Horse Performance) record."""
    year = decode_sjis(data_bytes, 11, 4)
    month = decode_sjis(data_bytes, 15, 2)
    day = decode_sjis(data_bytes, 17, 2)
    course_code = decode_sjis(data_bytes, 23, 2)
    race_num = decode_sjis(data_bytes, 29, 2)
    race_id = f"{year}{month}{day}{course_code}{race_num}"
    
    horse_id = decode_sjis(data_bytes, 60, 10)
    bracket = decode_sjis(data_bytes, 50, 1)
    horse_num = decode_sjis(data_bytes, 51, 2)
    finish_pos = decode_sjis(data_bytes, 85, 2)
    odds = decode_sjis(data_bytes, 219, 4)
    
    return {
        "race_id": race_id,
        "horse_id": horse_id,
        "bracket_num": int(bracket) if bracket.isdigit() else 0,
        "horse_num": int(horse_num) if horse_num.isdigit() else 0,
        "finish_pos": int(finish_pos) if finish_pos.isdigit() else 0,
        "odds": float(odds)/10 if odds.isdigit() else 0.0
    }

def parse_wh(data_bytes: bytes) -> dict:
    """Parse WH/0B11 (Horse Weight Flash) record."""
    horse_id = decode_sjis(data_bytes, 10, 10)
    weight = decode_sjis(data_bytes, 30, 3)
    return {
        "horse_id": horse_id,
        "weight": int(weight) if weight.isdigit() else 0
    }

def parse_odds(data_bytes: bytes) -> dict:
    """Parse 0B41 (Win/Place Odds Flash) record."""
    horse_id = decode_sjis(data_bytes, 10, 10)
    odds = decode_sjis(data_bytes, 30, 4)
    return {
        "horse_id": horse_id,
        "odds": float(odds)/10 if odds.isdigit() else 0.0
    }