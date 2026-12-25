"use client";
import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Clock } from "lucide-react";

function getTargetRaceDate(dates: string[]): string {
  if (!dates || dates.length === 0) return "";
  const sorted = [...dates].sort((a, b) => b.localeCompare(a));
  const now = new Date();
  const jst = new Date(now.getTime() + 9 * 3600 * 1000);
  const todayStr = `${jst.getUTCFullYear()}-${String(jst.getUTCMonth() + 1).padStart(2, "0")}-${String(jst.getUTCDate()).padStart(2, "0")}`;
  const hh = jst.getUTCHours();
  const tmr = new Date(jst.getTime() + 24 * 3600 * 1000);
  const tmrStr = `${tmr.getUTCFullYear()}-${String(tmr.getUTCMonth() + 1).padStart(2, "0")}-${String(tmr.getUTCDate()).padStart(2, "0")}`;

  if (hh >= 20 && sorted.includes(tmrStr)) return tmrStr;
  if (hh < 20 && sorted.includes(todayStr)) return todayStr;
  const pastOrToday = sorted.filter((d) => d <= (hh >= 20 ? tmrStr : todayStr));
  return pastOrToday.length > 0 ? pastOrToday[pastOrToday.length - 1] : sorted[sorted.length - 1];
}

function filterRecentTwoWeeks(dates: string[]): string[] {
  const desc = Array.from(new Set(dates.map((d) => String(d || "").slice(0, 10)).filter(Boolean))).sort((a, b) => b.localeCompare(a));
  return desc.slice(0, 8);
}


function normalizeStatusAndCount(race: any): { cleanStatus: string; headCount: number } {
  const raw = String(race?.status || "");
  const m = raw.match(/(\d+)\s*頭/);
  const extracted = m ? Number(m[1]) : 0;
  const headCount = Number(race?.horse_count || race?.entries_count || race?.num_horses || (Array.isArray(race?.entries) ? race.entries.length : 0) || extracted || 0);
  let cleanStatus = "分析中";
  if (race?.is_settled || raw.includes("確定")) {
    cleanStatus = "確定";
  } else if (raw.includes("最終結論")) {
    cleanStatus = "最終結論";
  } else if (raw.includes("分析中") || raw.includes("投票済")) {
    cleanStatus = "分析中";
  } else if (raw) {
    cleanStatus = raw.replace(/[（(][^）)]*[）)]/g, "").trim() || "分析中";
  }
  return { cleanStatus, headCount };
}

export default function RacesList() {
  const [races, setRaces] = useState<any[]>([]);
  const [selectedDate, setSelectedDate] = useState<string>("");
  const [selectedCourse, setSelectedCourse] = useState<string>("ALL");
  const [loading, setLoading] = useState(true);
  const [errMsg, setErrMsg] = useState<string>("");

  useEffect(() => {
    const loadRaces = async () => {
      const ts = Date.now();
      const _urls = (typeof window !== "undefined" && !/localhost|127\.0\.0\.1/.test(window.location.hostname))
        ? [`/keiba-m-system/data/races.json?t=${ts}`, `./data/races.json?t=${ts}`, `../data/races.json?t=${ts}`]
        : [`/api/races?t=${ts}`, `http://localhost:8000/api/races?t=${ts}`];
      for (const url of _urls) {
        try {
          const res = await fetch(url, { cache: "no-store" });
          if (!res.ok) continue;
          const data = await res.json();
          if (Array.isArray(data)) {
            setRaces(data);
            const recent = filterRecentTwoWeeks(data.map((r: any) => r.date));
            setSelectedDate(getTargetRaceDate(recent));
            setLoading(false);
            return;
          }
        } catch (e) {}
      }
      setErrMsg("バックエンドAPI (ポート8000) に接続できませんでした。");
      setLoading(false);
    };
    loadRaces();
  }, []);

  if (loading) return <div className="text-center p-10 animate-pulse">Loading Live Races...</div>;
  if (errMsg) return <div className="text-center p-10 text-rose-400">{errMsg}</div>;
  if (!Array.isArray(races) || races.length === 0) {
    return <div className="text-center p-10 text-slate-400">本日の開催レースはありません</div>;
  }

  const courseMap: Record<string, string> = { Tokyo: "東京", Kyoto: "京都", Hanshin: "阪神", Nakayama: "中山", Chukyo: "中京", Kokura: "小倉", Niigata: "新潟", Fukushima: "福島", Sapporo: "札幌", Hakodate: "函館" };
  const getCourseJp = (r: any) => {
    const raw = String(r?.course || r?.venue || "");
    if (courseMap[raw]) return courseMap[raw];
    const lbl = String(r?.name || r?.race_label || "");
    return Object.values(courseMap).find((jp) => lbl.startsWith(jp) || raw.includes(jp)) || raw || "他";
  };
  const dates = filterRecentTwoWeeks(races.map((r: any) => r.date));
  const activeDate = selectedDate && dates.includes(selectedDate) ? selectedDate : getTargetRaceDate(dates);
  const fmtChip = (d: string) => {
    if (d.length < 10) return d;
    const w = ["日", "月", "火", "水", "木", "金", "土"][new Date(d + "T00:00:00").getDay()] || "";
    return `${Number(d.slice(5, 7))}/${Number(d.slice(8, 10))}(${w})`;
  };
  const dateRaces = activeDate ? races.filter((r: any) => String(r?.date || "").startsWith(activeDate)) : races;
  const availCourses = Array.from(new Set(dateRaces.map(getCourseJp).filter(Boolean)));
  const activeCourse = selectedCourse !== "ALL" && availCourses.includes(selectedCourse) ? selectedCourse : "ALL";
  const filteredRaces = activeCourse === "ALL" ? dateRaces : dateRaces.filter((r: any) => getCourseJp(r) === activeCourse);

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold text-slate-100 mb-3">開催レース一覧</h1>
      <div className="flex items-center gap-1.5 overflow-x-auto pb-1">
        {[...dates].sort((a, b) => b.localeCompare(a)).map((dt) => (
          <button key={dt} type="button" onClick={() => { setSelectedDate(dt); setSelectedCourse("ALL"); }}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold border whitespace-nowrap transition ${activeDate === dt ? "bg-emerald-600 border-emerald-400 text-white shadow" : "bg-slate-800 border-slate-700 text-slate-300 hover:bg-slate-700"}`}>
            {fmtChip(dt)} ({races.filter((r: any) => String(r?.date || "").startsWith(dt)).length}R)
          </button>
        ))}
      </div>
      <div className="flex items-center gap-1.5 overflow-x-auto pb-1">
        <button type="button" onClick={() => setSelectedCourse("ALL")}
          className={`px-3 py-1.5 rounded-lg text-xs font-bold border whitespace-nowrap transition ${activeCourse === "ALL" ? "bg-sky-600 border-sky-400 text-white shadow" : "bg-slate-800/90 border-slate-700 text-slate-300 hover:bg-slate-700"}`}>
          全場 ({dateRaces.length}R)
        </button>
        {availCourses.map((c) => (
          <button key={c} type="button" onClick={() => setSelectedCourse(c)}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold border whitespace-nowrap transition ${activeCourse === c ? "bg-sky-600 border-sky-400 text-white shadow" : "bg-slate-800/90 border-slate-700 text-slate-300 hover:bg-slate-700"}`}>
            {c} ({dateRaces.filter((r: any) => getCourseJp(r) === c).length}R)
          </button>
        ))}
      </div>
      <div className="space-y-3">
        {filteredRaces.map(race => (
          <Link 
            key={race.id} 
            href={`/races/${race.id}`}
            className={`block bg-slate-800 p-4 rounded-xl border transition-colors ${
              race.active ? "border-blue-500/50 hover:border-blue-400" : "border-slate-700 opacity-70"
            }`}
          >
            {(() => {
              const { cleanStatus, headCount } = normalizeStatusAndCount(race);
              const hasFire = Boolean(race.has_pick || (Array.isArray(race.pick_horses) && race.pick_horses.length > 0));
              return (
                <div className="flex justify-between items-start gap-2 mb-2">
                  <div>
                    <div className="flex items-center gap-2 text-xs text-slate-400 mb-1">
                      <Clock size={14} /> {race.time}
                    </div>
                    <div className="font-bold text-slate-100 text-lg">
                      {race.name}
                      {headCount > 0 && <span className="ml-1.5 text-sm font-normal text-slate-300">({headCount}頭)</span>}
                      <span className="ml-1.5 text-xs font-normal text-slate-500">[{race.id}]</span>
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0 flex-wrap justify-end">
                    <span className={`text-xs px-2.5 py-1 rounded font-bold ${
                      cleanStatus === "確定"
                        ? "bg-amber-500/20 text-amber-300 border border-amber-500/50"
                        : cleanStatus === "最終結論"
                        ? "bg-sky-500/20 text-sky-300 border border-sky-500/50"
                        : cleanStatus === "分析中"
                        ? "bg-emerald-900/50 text-emerald-400 border border-emerald-800"
                        : "bg-slate-700 text-slate-400"
                    }`}>
                      {cleanStatus}
                    </span>
                    {hasFire && (
                      <span
                        title={Array.isArray(race.pick_horses) ? race.pick_horses.join(" / ") : "本命選出あり"}
                        className="inline-flex items-center gap-0.5 text-xs px-2.5 py-1 rounded font-extrabold bg-amber-500/20 text-amber-300 border border-amber-400/70 shadow-sm"
                      >
                        🔥 本命あり
                      </span>
                    )}
                  </div>
                </div>
              );
            })()}
            <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate-300">
              <span>{race.class}</span>
              {race.pace_label && (
                <span className={`text-xs px-2 py-0.5 rounded font-bold border ${
                  String(race.pace_label).includes("ハイ") || String(race.pace_label).includes("速め")
                    ? "bg-rose-950/60 text-rose-300 border-rose-700/60"
                    : String(race.pace_label).includes("スロー") || String(race.pace_label).includes("遅め")
                    ? "bg-sky-950/60 text-sky-300 border-sky-700/60"
                    : "bg-slate-700/70 text-slate-200 border-slate-600"
                }`}>
                  {race.pace_label}
                </span>
              )}
            </div>
          </Link>
        ))}
      </div>
    </div>
  );
}
