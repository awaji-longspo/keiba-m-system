"use client";
import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Clock, Flame, PauseCircle } from "lucide-react";

export default function RaceDetailPage() {
  const params = useParams();
  const raceId = Array.isArray(params?.id) ? params.id[0] : params?.id;
  const [race, setRace] = useState<any>(null);
  const [siblingRaces, setSiblingRaces] = useState<any[]>([]);
  const [sortMode, setSortMode] = useState<"umaban" | "score">("umaban");
  const [loading, setLoading] = useState(true);
  const [errMsg, setErrMsg] = useState("");

  useEffect(() => {
    if (!raceId) return;
    const loadDetail = async () => {
      const _ts = Date.now();
      const _bp = (typeof window !== "undefined" && window.location.pathname.startsWith("/keiba-m-system")) ? "/keiba-m-system" : "";
      const _urls = (typeof window !== "undefined" && !/localhost|127\.0\.0\.1/.test(window.location.hostname))
        ? [`${_bp}/data/races/${raceId}.json`, `../../data/races/${raceId}.json`]
        : [`/api/races/${raceId}`, `http://localhost:8000/api/races/${raceId}`];
      for (const url of _urls) {
        try {
          const res = await fetch(url, { cache: "no-store" });
          if (!res.ok) continue;
          const data = await res.json();
          if (data && Array.isArray(data.entries)) {
            setRace(data);
            setLoading(false);
            return;
          }
        } catch (e) {
          // 次のURLを試行
        }
      }
      setErrMsg("レース詳細データを取得できませんでした。");
      setLoading(false);
    };
    const loadSiblings = async () => {
      const _bp = (typeof window !== "undefined" && window.location.pathname.startsWith("/keiba-m-system")) ? "/keiba-m-system" : "";
      const _listUrls = (typeof window !== "undefined" && !/localhost|127\.0\.0\.1/.test(window.location.hostname))
        ? [`${_bp}/data/races.json`, `../../data/races.json`]
        : [`/api/races`, `http://localhost:8000/api/races`];
      const prefix10 = String(raceId).slice(0, 10);
      for (const u of _listUrls) {
        try {
          const r = await fetch(u, { cache: "no-store" });
          if (!r.ok) continue;
          const arr = await r.json();
          if (Array.isArray(arr)) {
            const sameCourse = arr
              .filter((x: any) => String(x.race_id || x.id || "").startsWith(prefix10))
              .sort((a: any, b: any) => Number(a.race_num ?? String(a.race_id || a.id).slice(-2)) - Number(b.race_num ?? String(b.race_id || b.id).slice(-2)));
            if (sameCourse.length > 0) {
              setSiblingRaces(sameCourse);
              return;
            }
          }
        } catch (e) {}
      }
    };
    loadDetail();
    loadSiblings();
  }, [raceId]);

  if (loading) return <div className="p-10 text-center animate-pulse text-slate-300">Loading Race Data...</div>;
  if (errMsg || !race) return <div className="p-10 text-center text-rose-400">{errMsg || "データがありません"}</div>;

  return (
    <div className="space-y-6">
      {(() => {
        const curIdx = siblingRaces.findIndex((x: any) => String(x.race_id || x.id) === String(raceId));
        const prevRace = curIdx > 0 ? siblingRaces[curIdx - 1] : null;
        const nextRace = curIdx >= 0 && curIdx < siblingRaces.length - 1 ? siblingRaces[curIdx + 1] : null;
        const prevId = prevRace ? String(prevRace.race_id || prevRace.id) : "";
        const nextId = nextRace ? String(nextRace.race_id || nextRace.id) : "";
        const prevNum = prevRace ? Number(prevRace.race_num ?? prevId.slice(-2)) : 0;
        const nextNum = nextRace ? Number(nextRace.race_num ?? nextId.slice(-2)) : 0;
        return (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Link href="/" className="inline-flex items-center gap-2 text-sm text-slate-400 hover:text-slate-200">
              <ArrowLeft size={16} /> レース一覧へ戻る
            </Link>
            <div className="flex items-center gap-2">
              {prevRace ? (
                <Link
                  href={`/races/${prevId}`}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-bold bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-600 transition"
                >
                  ◀ {race.course}{prevNum}R
                </Link>
              ) : (
                <span className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-bold bg-slate-900/50 text-slate-600 border border-slate-800 cursor-not-allowed">
                  ◀ 前R
                </span>
              )}
              {nextRace ? (
                <Link
                  href={`/races/${nextId}`}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-bold bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-600 transition"
                >
                  {race.course}{nextNum}R ▶
                </Link>
              ) : (
                <span className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-bold bg-slate-900/50 text-slate-600 border border-slate-800 cursor-not-allowed">
                  次R ▶
                </span>
              )}
              <span className="text-xs text-slate-500 hidden sm:inline ml-1">ID: {race.race_id}</span>
            </div>
          </div>
        );
      })()}

      <div className="bg-slate-800 p-5 rounded-xl border border-slate-700">
        <div className="flex items-center gap-2 text-xs text-slate-400 mb-1">
          <Clock size={14} /> {race.time} ｜ {race.class}
        </div>
        <div className="flex items-center gap-3">
          <h1 className="text-2xl font-bold text-slate-100">{race.name}</h1>
          {race.is_settled && (
            <span className="text-xs px-2.5 py-1 rounded font-bold bg-amber-500/20 text-amber-300 border border-amber-500/50">
              確定
            </span>
          )}
        </div>
        {race.pace_label && (
          <div className="mt-3 pt-3 border-t border-slate-700/80 flex flex-wrap items-center gap-2 text-xs">
            <span className={`px-2.5 py-1 rounded font-bold border ${
              String(race.pace_label).includes("ハイ") || String(race.pace_label).includes("速め")
                ? "bg-rose-950/70 text-rose-300 border-rose-600/60"
                : String(race.pace_label).includes("スロー") || String(race.pace_label).includes("遅め")
                ? "bg-sky-950/70 text-sky-300 border-sky-600/60"
                : "bg-slate-700 text-slate-200 border-slate-600"
            }`}>
              想定ペース: {race.pace_label}
            </span>
            {race.pace_reason && (
              <span className="text-slate-300">{race.pace_reason}</span>
            )}
          </div>
        )}
      </div>

      {race.entries.length === 0 ? (
        <div className="bg-slate-800/50 p-8 rounded-xl border border-slate-700 text-center text-slate-400">
          出馬表データが登録されていません
        </div>
      ) : (
        <div className="overflow-x-auto bg-slate-800 rounded-xl border border-slate-700">
          
      <div className="flex items-center justify-end gap-2 mb-3">
        <span className="text-xs text-slate-400">並び順:</span>
        <button
          type="button"
          onClick={() => setSortMode("umaban")}
          className={`px-3 py-1.5 text-xs font-semibold rounded-md border transition ${
            sortMode === "umaban"
              ? "bg-emerald-600 text-white border-emerald-500"
              : "bg-slate-800 text-slate-300 border-slate-700 hover:bg-slate-700"
          }`}
        >
          馬番順
        </button>
        <button
          type="button"
          onClick={() => setSortMode("score")}
          className={`px-3 py-1.5 text-xs font-semibold rounded-md border transition ${
            sortMode === "score"
              ? "bg-amber-600 text-white border-amber-500"
              : "bg-slate-800 text-slate-300 border-slate-700 hover:bg-slate-700"
          }`}
        >
          評価順 (Mスコア)
        </button>
      </div>
      <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b border-slate-700 text-slate-400 text-xs">
                <th className="p-2 md:p-3 sticky left-0 z-20 bg-slate-800 whitespace-nowrap">馬番</th>
                <th className="p-2 md:p-3 sticky left-12 z-20 bg-slate-800 whitespace-nowrap border-r border-slate-700">馬名</th>
                <th className="p-3">単勝オッズ (人気)</th>
                <th className="p-3">馬体重</th>
                <th className="p-3">Mの法則 期待値 / 判定</th>
                <th className="p-3">根拠ファクター</th>
                <th className="p-2 md:p-3 text-center">着順</th>
                <th className="p-2 md:p-3 text-right">単勝配当</th>
                <th className="p-2 md:p-3 text-right">複勝配当</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-700/60">
              {[...race.entries].sort((a: any, b: any) => sortMode === "score" ? (((Number(a.pick_rank ?? 99) - Number(b.pick_rank ?? 99))) || (Number(b.m_score ?? -1) - Number(a.m_score ?? -1)) || (Number(b.popularity ?? 0) - Number(a.popularity ?? 0)) || (Number(b.odds ?? 0) - Number(a.odds ?? 0))) : (Number(a.horse_num ?? a.umaban ?? 999) - Number(b.horse_num ?? b.umaban ?? 999))).map((e: any) => {
                const isGo = String(e.judge || "").includes("GO");
                return (
                  <tr
                    key={e.horse_num}
                    className={
                      isGo
                        ? "bg-emerald-950/40 hover:bg-emerald-950/60"
                        : e.is_target
                        ? "bg-blue-950/30 hover:bg-blue-950/50"
                        : "hover:bg-slate-700/40"
                    }
                  >
                    <td className="p-2 md:p-3 font-mono sticky left-0 z-10 bg-slate-900/95 whitespace-nowrap">
                      <span className="text-[11px] text-slate-400 mr-0.5">{e.bracket_num}</span>
                      <span className="font-bold text-slate-100">{e.horse_num}</span>
                    </td>
                    <td className="p-2 md:p-3 font-bold text-slate-100 sticky left-12 z-10 bg-slate-900/95 whitespace-nowrap border-r border-slate-700/80 text-xs md:text-sm">
                      <div>
                        <span>{e.horse_name}</span>
                        {e.sex_age && <span className="ml-1.5 px-1.5 py-0.2 rounded bg-slate-700 text-[10px] font-normal text-sky-200">{e.sex_age}</span>}
                      </div>
                      {(e.jockey || e.trainer) && (
                        <div className="text-[10px] font-normal text-slate-400 mt-0.5">
                          {[e.jockey, e.trainer ? `${e.trainer}厩舎` : ""].filter(Boolean).join(" / ")}
                        </div>
                      )}
                    </td>
                    <td className="p-3">
                      {e.odds > 0 ? (
                        <span className="font-bold text-amber-300">
                          {e.odds.toFixed(1)}倍{" "}
                          <span className="text-xs font-normal text-slate-400">({e.popularity}人気)</span>
                        </span>
                      ) : (
                        <span className="text-slate-500">未取得</span>
                      )}
                    </td>
                    <td className="p-2 md:p-3 text-slate-300 whitespace-nowrap">
                      {e.weight > 0 ? (
                        <div className="space-y-0.5">
                          <div>{`${e.weight}kg (${e.weight_diff >= 0 ? "+" : ""}${e.weight_diff})`}</div>
                          {e.best_weight > 0 && (
                            <div className="text-[11px] text-slate-400">
                              基準 {e.best_weight}kg
                              {e.weight_grade === "S" && <span className="ml-1 px-1.5 py-0.2 rounded bg-emerald-600/80 text-white font-bold">理想絞り</span>}
                              {e.weight_grade === "A" && <span className="ml-1 px-1.5 py-0.2 rounded bg-sky-700/80 text-sky-100 font-bold">好馬体</span>}
                              {e.weight_grade === "D" && <span className="ml-1 px-1.5 py-0.2 rounded bg-rose-700/80 text-rose-100 font-bold">警告</span>}
                            </div>
                          )}
                        </div>
                      ) : "-"}
                    </td>
                    <td className="p-3">
                      {e.is_target ? (
                        <div className="space-y-1">
                          <div className="flex items-center gap-2">
                            <span className="font-bold text-emerald-400">EV {e.ev.toFixed(2)}</span>
                            <span className="text-xs text-slate-400">(ROI {e.best_roi.toFixed(1)}%)</span>
                          </div>
                          <span
                            className={`inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded font-bold ${
                              isGo
                                ? "bg-emerald-600 text-white"
                                : "bg-slate-700 text-slate-300"
                            }`}
                          >
                            {isGo ? <Flame size={12} /> : <PauseCircle size={12} />}
                            {e.judge}
                          </span>
                        </div>
                      ) : (
                        <span className="text-xs text-slate-500">-</span>
                      )}
                    </td>
                    <td className="p-2 md:p-3 text-xs text-slate-300 max-w-xs">{e.reason || "-"}</td>
                    <td className="p-2 md:p-3 text-center font-mono">
                      {e.finish_rank > 0 ? (
                        <span className={`inline-block min-w-[2rem] px-2 py-0.5 rounded font-bold ${
                          e.finish_rank === 1
                            ? "bg-amber-500 text-slate-950"
                            : e.finish_rank === 2
                            ? "bg-slate-300 text-slate-900"
                            : e.finish_rank === 3
                            ? "bg-amber-700 text-white"
                            : "text-slate-400"
                        }`}>
                          {e.finish_rank}着
                        </span>
                      ) : (
                        <span className="text-slate-600">-</span>
                      )}
                    </td>
                    <td className="p-2 md:p-3 text-right font-mono font-bold text-amber-300">
                      {e.win_payout > 0 ? `${e.win_payout.toLocaleString()}円` : "-"}
                    </td>
                    <td className="p-2 md:p-3 text-right font-mono font-bold text-emerald-300">
                      {e.place_payout > 0 ? `${e.place_payout.toLocaleString()}円` : "-"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}