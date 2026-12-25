import sys

# Windows environment ONLY. Do not crash on non-Windows but make it aware.
if sys.platform == "win32":
    try:
        import win32com.client
        import pythoncom
    except ImportError:
        pass

class JVLinkClient:
    """COM Wrapper for JRA-VAN JV-Link."""
    
    def __init__(self):
        self.is_initialized = False
        self.error = None
        if sys.platform != "win32":
            self.error = "JV-Link is only supported on Windows."
            return
            
        try:
            pythoncom.CoInitialize()
            self.jv = win32com.client.Dispatch("JVDTLab.JVLink")
            self.is_initialized = True
        except Exception as e:
            self.is_initialized = False
            self.error = str(e)
            
    def init(self) -> int:
        """Initialize JVLink"""
        if not self.is_initialized:
            return -1
        # 'UNKNOWN' is placeholder. Actual setup requires JRA-VAN Sid if requested.
        return self.jv.JVInit("UNKNOWN")
        
    def open(self, data_spec: str, start_time: str, option: int) -> int:
        """Open JVLink data stream. Data specs like 'RACE' (RA/SE)."""
        if not self.is_initialized:
            return -1
        return self.jv.JVOpen(data_spec, start_time, option, 0, 0, "")
        
    def read(self):
        """Read data from the stream."""
        if not self.is_initialized:
            return -1, "", ""
        # 200000 is standard buffer size for JRA-VAN records
        ret, buff, fname = self.jv.JVRead(200000, "", "")
        return ret, buff, fname
        
    def close(self):
        """Close JVLink connection."""
        if not self.is_initialized:
            return
        self.jv.JVClose()
        
    def rt_open(self, data_spec: str, key: str) -> int:
        """Real-time Open for Flash Data (0B11, 0B41, etc.)."""
        if not self.is_initialized:
            return -1
        return self.jv.JVRTOpen(data_spec, key)