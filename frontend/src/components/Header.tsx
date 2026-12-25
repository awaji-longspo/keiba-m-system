"use client";
import React, { useEffect, useState } from "react";
import { AlertOctagon, CheckCircle } from "lucide-react";

export default function Header() {
  const [mode, setMode] = useState("PAPER_TRADE");
  const [killSwitch, setKillSwitch] = useState(false);
  const [isLocal, setIsLocal] = useState(false);

  useEffect(() => {
    const local =
      typeof window !== "undefined" &&
      /^(localhost|127\.0\.0\.1)$/.test(window.location.hostname);
    setIsLocal(local);

    const _bp =
      typeof window !== "undefined" &&
      window.location.pathname.startsWith("/keiba-m-system")
        ? "/keiba-m-system"
        : "";
    fetch(local ? "/api/state" : `${_bp}/data/state.json`)
      .then((res) => res.json())
      .then((data) => {
        if (data.mode) setMode(data.mode);
        if (data.kill_switch !== undefined) setKillSwitch(data.kill_switch);
      })
      .catch((err) => console.error("Failed to fetch state:", err));
  }, []);

  const toggleMode = async () => {
    if (!isLocal) return;
    const modes = ["BACKTEST", "PAPER_TRADE", "LIVE_TRADE"];
    const nextMode = modes[(modes.indexOf(mode) + 1) % modes.length];

    try {
      const res = await fetch("/api/mode", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: nextMode }),
      });
      const data = await res.json();
      setMode(data.mode);
    } catch (e) {
      console.error(e);
    }
  };

  const toggleKillSwitch = async () => {
    if (!isLocal) return;
    try {
      const res = await fetch("/api/kill_switch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ active: !killSwitch }),
      });
      const data = await res.json();
      setKillSwitch(data.kill_switch);
    } catch (e) {
      console.error(e);
    }
  };

  return (
    <header className="sticky top-0 z-50 flex items-center justify-between px-4 py-3 bg-slate-800 border-b border-slate-700 shadow-md">
      <div
        onClick={isLocal ? toggleMode : undefined}
        className={`px-3 py-1 text-xs font-bold rounded ${
          isLocal ? "cursor-pointer" : "cursor-default"
        } ${
          mode === "BACKTEST"
            ? "bg-blue-600 text-white"
            : mode === "PAPER_TRADE"
            ? "bg-yellow-500 text-black"
            : "bg-red-600 text-white"
        }`}
      >
        [{mode}]
      </div>

      {isLocal && (
        <button
          onClick={toggleKillSwitch}
          className={`flex items-center gap-1 px-3 py-1 font-bold rounded transition-colors ${
            killSwitch
              ? "bg-red-600 text-white animate-pulse"
              : "bg-slate-700 text-slate-300"
          }`}
        >
          {killSwitch ? <AlertOctagon size={18} /> : <CheckCircle size={18} />}
          {killSwitch ? "HALTED" : "KILL SWITCH"}
        </button>
      )}
    </header>
  );
}
