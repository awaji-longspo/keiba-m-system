"use client";
import { shortenRaceName } from "@/lib/raceName";
import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Clock, Flame, PauseCircle } from "lucide-react";

const SHOW_RENJIKU_UI = false; // temporary hide (renjiku = honmei internally)

export default function RaceDetailPage() {
  const params = useParams();
  const raceId = Array.isArray(params?.id) ? params.id[0] : params?.id;
  const [race, setRace] = useState<any>(null);
  const [siblingRaces, setSiblingRaces] = useState<any[]>([]);
  const [sortMode, setSortMode] = useState<"umaban" | "score">("umaban");
  const [sortKey, setSortKey] = useState<"horse_num" | "odds" | "ev" | "base_ability" | "m_score" | "finish_rank">("m_score");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const handleSort = (key: "horse_num" | "odds" | "ev" | "base_ability" | "m_score" | "finish_rank") => {
    if (sortKey === key) setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    else { setSortKey(key); setSortDir(key === "horse_num" || key === "odds" || key === "finish_rank" ? "asc" : "desc"); }
  };
  const sortArrow = (key: string) => (sortKey === key ? (sortDir === "asc" ? " ▲" : " ▼") : "");
  const [loading, setLoading] = useState(true);
  const [errMsg, setErrMsg] = useState("");

  useEffect(() => {
    if (!raceId) return;
    const loadDetail = async () => {
      const _ts = Date.now();
      const _bp = (typeof window !== "undefined" && window.location.pathname.startsWith("/keiba-m-system")) ? "/keiba-m-system" : "";
      const _urls = (typeof window !== "undefined" && !/localhost|127\.0\.0\.1/.test(window.location.hostname))
        ? [`${_bp}/data/races/${raceId}.json`, `../../data/races/${raceId}.json`]
        : [`/api/races/${raceId}`, `http://127.0.0.1:8000/api/races/${raceId}`, `/data/races/${raceId}.json?t=${_ts}`];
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
        : [`/api/races`, `http://127.0.0.1:8000/api/races`, `/data/races.json`];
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
          <h1 className="text-2xl font-bold text-slate-100">{shortenRaceName(race.name)}</h1>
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

        {/* 位置取りショック想定馬（想定隊列の上：ポジ上段青／ネガ下段赤・脚質順→馬番順） */}
        {Array.isArray(race.position_shocks) && race.position_shocks.length > 0 && (() => {
          const styleOrder: Record<string, number> = { nige: 0, senko: 1, sashi: 2, oikomi: 3 };
          const styleMap = new Map<number, number>();
          (['nige', 'senko', 'sashi', 'oikomi'] as const).forEach((k) => {
            (race.formation?.[k] ?? []).forEach((h: any) => {
              const hn = Number(typeof h === 'number' ? h : (h?.horse_num ?? h?.umaban ?? 0));
              if (hn) styleMap.set(hn, styleOrder[k]);
            });
          });
          const sortShock = (a: any, b: any) => {
            const sa = styleMap.get(Number(a.horse_num)) ?? 9;
            const sb = styleMap.get(Number(b.horse_num)) ?? 9;
            if (sa !== sb) return sa - sb;
            return Number(a.horse_num) - Number(b.horse_num);
          };
          const isNegShock = (sh: any) => {
            if (typeof sh.score_delta === 'number' && sh.score_delta < 0) return true;
            const code = String(sh.type_code || '');
            const label = String(sh.type_label || '');
            return (
              code === 'CONGESTED_NIGE' ||
              code === 'BLOCKED_NIGE' ||
              label.includes('先行激化') ||
              label.includes('揉まれ') ||
              label.includes('集中削がれ') ||
              label.includes('反動') ||
              label.includes('鮮度落ち')
            );
          };
          const posShocks = race.position_shocks.filter((sh: any) => !isNegShock(sh)).sort(sortShock);
          const negShocks = race.position_shocks.filter((sh: any) => isNegShock(sh)).sort(sortShock);

          const renderBadge = (sh: any, isNeg: boolean) => {
            const badgeStyle = isNeg
              ? "border-rose-500/60 bg-rose-950/40 text-rose-200"
              : "border-sky-500/60 bg-sky-950/40 text-sky-200";
            const tagStyle = isNeg
              ? "bg-rose-600/30 text-rose-200 border-rose-500/50"
              : "bg-sky-600/30 text-sky-200 border-sky-500/50";
            const deltaText = typeof sh.score_delta === 'number' && sh.score_delta !== 0
              ? `${sh.score_delta > 0 ? '+' : ''}${sh.score_delta}pt`
              : '';
            const reasonText = (sh.reason || sh.comment || deltaText || '').trim();
            return (
              <div
                key={`${sh.horse_num}_${sh.type_code || sh.type_label}`}
                className={`px-2 py-1 rounded-lg border flex flex-wrap items-center gap-1.5 ${badgeStyle}`}
              >
                <span className={`px-1.5 py-0.2 rounded border text-[11px] font-bold ${tagStyle}`}>
                  {sh.type_label}
                </span>
                <span className="font-bold text-white">
                  {sh.horse_num}番 {sh.horse_name}
                </span>
                {reasonText && <span className="text-[11px] text-slate-300">({reasonText})</span>}
              </div>
            );
          };

          return (
            <div className="mt-3 pt-3 border-t border-slate-700/80 space-y-2">
              <div className="text-xs font-bold text-amber-300 flex items-center gap-1.5">
                <span>⚡ 位置取りショック想定馬 ({race.position_shocks.length}頭)</span>
              </div>
              {posShocks.length > 0 && (
                <div className="flex flex-wrap gap-1.5 text-xs">
                  {posShocks.map((sh: any) => renderBadge(sh, false))}
                </div>
              )}
              {negShocks.length > 0 && (
                <div className="flex flex-wrap gap-1.5 text-xs pt-1 border-t border-slate-800/80">
                  {negShocks.map((sh: any) => renderBadge(sh, true))}
                </div>
              )}
            </div>
          );
        })()}

        {/* 想定隊列バランス（重賞カルテと同構造：前 → 後ろ） */}
        {race.formation && (
          <div className="mt-3 pt-3 border-t border-slate-700/80">
            <div className="text-xs font-bold text-slate-300 mb-2 flex items-center gap-1.5">
              <span>🧭 想定隊列バランス（前 → 後ろ）</span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
              {[
                { label: "逃げ", items: race.formation.nige || [], color: "border-rose-600/60 bg-rose-950/30" },
                { label: "先行", items: race.formation.senko || [], color: "border-amber-600/60 bg-amber-950/30" },
                { label: "差し", items: race.formation.sashi || [], color: "border-sky-600/60 bg-sky-950/30" },
                { label: "追込", items: race.formation.oikomi || [], color: "border-indigo-600/60 bg-indigo-950/30" },
              ].map((grp) => {
                const shockNums = new Set(
                  Array.isArray(race.position_shocks) ? race.position_shocks.map((s: any) => Number(s.horse_num)) : []
                );
                return (
                  <div key={grp.label} className={`p-2 rounded-lg border ${grp.color}`}>
                    <div className="font-bold text-slate-200 mb-1">
                      {grp.label} ({grp.items.length}頭)
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {grp.items.length > 0 ? (
                        grp.items.map((h: any) => {
                          const hasShock = shockNums.has(Number(h.horse_num));
                          return (
                            <span
                              key={h.horse_num}
                              className={`px-1.5 py-0.5 rounded text-[11px] ${
                                hasShock
                                  ? "bg-amber-950/90 text-amber-200 border border-amber-400/70 font-bold"
                                  : "bg-slate-900 text-slate-200"
                              }`}
                            >
                              {h.horse_num}.{String(h.horse_name || "").slice(0, 6)}
                            </span>
                          );
                        })
                      ) : (
                        <span className="text-slate-500 text-[11px]">-</span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {race.strategy_banner && (
        <div className="bg-slate-800/90 p-4 rounded-xl border border-amber-500/40 space-y-2.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {race.strategy_banner.shadow_label && !/検証[BCＢＣ]|SHADOW_[BC]/.test(String(race.strategy_banner.shadow_label)) && (
                <span className="px-2.5 py-1 rounded font-extrabold bg-amber-500/20 text-amber-300 border border-amber-400/60">
                  {race.strategy_banner.shadow_label}
                </span>
              )}
              {race.strategy_banner.shadow_horse && race.strategy_banner.shadow_horse !== race.strategy_banner.axis_horse && (
                <span className="font-bold text-slate-100 text-sm">
                  本命: <span className="text-sky-300">{race.strategy_banner.shadow_horse}</span>
                </span>
              )}
            </div>
            {race.strategy_banner.fav_badge && race.strategy_banner.fav_hnum > 0 && (
              <span className={`px-2.5 py-1 rounded font-bold border ${
                String(race.strategy_banner.fav_type).includes("FADE")
                  ? "bg-rose-950/80 text-rose-300 border-rose-500/60"
                  : String(race.strategy_banner.fav_type).includes("HIMO")
                  ? "bg-amber-950/80 text-amber-300 border-amber-500/60"
                  : "bg-slate-700/80 text-slate-200 border-slate-600"
              }`}>
                1人気 {race.strategy_banner.fav_hnum}番{race.strategy_banner.fav_name}({Number(race.strategy_banner.fav_odds || 0).toFixed(1)}倍): {race.strategy_banner.fav_badge}
              </span>
            )}
          </div>
          {race.strategy_banner.axis_horse && (
            <div className="pt-1.5 text-sm font-bold text-slate-100">
              {SHOW_RENJIKU_UI && (
                <span>連軸: <span className="text-emerald-300">{race.strategy_banner.axis_horse}</span></span>
              )}
            </div>
          )}
          {Array.isArray(race.strategy_banner.wide_picks) && race.strategy_banner.wide_picks.length > 0 && (
            <div className="pt-1.5 border-t border-slate-700/80 text-xs text-amber-200 flex flex-wrap items-center gap-2">
              <strong className="text-amber-300">ワイド推奨 ({race.strategy_banner.wide_picks.length}点):</strong>
              {race.strategy_banner.wide_picks.map((w: any, idx: number) => (
                <span key={idx} className="px-2 py-0.5 rounded bg-amber-950/70 border border-amber-500/40 font-mono">
                  {w.label || `${w.axis_hnum}-${w.opp_hnum}`}
                </span>
              ))}
            </div>
          )}
          {Array.isArray(race.strategy_banner.umaren_opps) && race.strategy_banner.umaren_opps.length > 0 && (
            <div className="pt-2 border-t border-slate-700/80 flex flex-wrap items-center gap-x-4 gap-y-1 text-slate-300">
              <span>
                <strong className="text-sky-300">馬単・馬連相手(M上位3頭):</strong> {race.strategy_banner.umaren_opps.join(" / ")}
              </span>
              {Array.isArray(race.strategy_banner.sanrentan_opps) && race.strategy_banner.sanrentan_opps.length > 0 && (
                <span>
                  <strong className="text-purple-300">3連単相手(基礎+M上位):</strong> {race.strategy_banner.sanrentan_opps.join(" / ")}
                </span>
              )}
            </div>
          )}
        </div>
      )}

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
              <tr className="border-b border-slate-700 text-slate-400 text-xs select-none">
                <th onClick={() => handleSort("horse_num")} className="p-2 md:p-3 sticky left-0 z-20 bg-slate-800 whitespace-nowrap cursor-pointer hover:text-slate-200">馬番{sortArrow("horse_num")}</th>
                <th className="p-2 md:p-3 sticky left-12 z-20 bg-slate-800 whitespace-nowrap border-r border-slate-700">馬名</th>
                <th onClick={() => handleSort("odds")} className="p-3 whitespace-nowrap cursor-pointer hover:text-slate-200">単勝オッズ (人気){sortArrow("odds")}</th>
                <th className="p-3 whitespace-nowrap">馬体重</th>
                <th className="p-3 whitespace-nowrap">判定</th>
                <th onClick={() => handleSort("ev")} className="p-3 text-right whitespace-nowrap cursor-pointer hover:text-slate-200">M期待値(EV){sortArrow("ev")}</th>
                <th onClick={() => handleSort("base_ability")} className="p-3 text-right whitespace-nowrap cursor-pointer hover:text-slate-200">基礎能力{sortArrow("base_ability")}</th>
                <th onClick={() => handleSort("m_score")} className="p-3 text-right whitespace-nowrap cursor-pointer hover:text-slate-200">Mスコア{sortArrow("m_score")}</th>
                <th className="p-3">根拠ファクター</th>
                <th onClick={() => handleSort("finish_rank")} className="p-2 md:p-3 text-center whitespace-nowrap cursor-pointer hover:text-slate-200">着順{sortArrow("finish_rank")}</th>
                <th className="p-2 md:p-3 text-right whitespace-nowrap">単勝配当</th>
                <th className="p-2 md:p-3 text-right whitespace-nowrap">複勝配当</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-700/60">
              {[...race.entries].sort((a: any, b: any) => {
                const mult = sortDir === "asc" ? 1 : -1;
                if (sortKey === "horse_num") return mult * (Number(a.horse_num ?? a.umaban ?? 999) - Number(b.horse_num ?? b.umaban ?? 999));
                if (sortKey === "odds") return mult * ((Number(a.odds || 9999)) - (Number(b.odds || 9999)));
                if (sortKey === "finish_rank") return mult * ((Number(a.finish_rank || 99)) - (Number(b.finish_rank || 99)));
                if (sortKey === "ev") return mult * (Number(a.ev ?? a.m_ev ?? -1) - Number(b.ev ?? b.m_ev ?? -1));
                if (sortKey === "base_ability") return mult * (Number(a.base_ability ?? -1) - Number(b.base_ability ?? -1));
                return mult * (Number(a.m_score ?? -1) - Number(b.m_score ?? -1));
              }).map((e: any) => {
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
                      {(e.fav_danger_badge || String(e.judge || "").includes("消耗") || String(e.judge || "").includes("危険")) && (
                        <div className="mt-0.5 flex flex-wrap gap-1 max-w-[180px] whitespace-normal">
                          {e.fav_danger_badge && (
                            <span className="inline-block px-1.5 py-0.5 rounded bg-rose-900/90 text-[10px] font-bold text-rose-200 border border-rose-500/60 leading-tight">
                              {e.fav_danger_badge}
                            </span>
                          )}
                          {(String(e.judge || "").includes("消耗") || String(e.judge || "").includes("危険")) && (
                            <span className="inline-block px-1.5 py-0.5 rounded bg-rose-950/90 text-[10px] font-bold text-rose-300 border border-rose-500/50 leading-tight">
                              {String(e.judge)}
                            </span>
                          )}
                        </div>
                      )}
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
                    <td className="p-2 md:p-3 whitespace-nowrap">
                      {e.judge ? (
                        (() => {
                          const jStr = String(e.judge);
                          const isDanger = jStr.includes("消耗") || jStr.includes("危険");
                          const label = isDanger ? "消耗消し" : jStr;
                          return (
                            <span
                              title={jStr}
                              className={`inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded font-bold ${
                                isGo
                                  ? "bg-emerald-600 text-white"
                                  : isDanger
                                  ? "bg-rose-900/80 text-rose-200 border border-rose-500/40"
                                  : "bg-slate-700 text-slate-300"
                              }`}
                            >
                              {isGo ? <Flame size={12} /> : <PauseCircle size={12} />}
                              {label}
                            </span>
                          );
                        })()
                      ) : (
                        <span className="text-xs text-slate-500">-</span>
                      )}
                    </td>
                    <td className="p-3 text-right font-mono whitespace-nowrap">
                      {Number(e.ev ?? e.m_ev ?? 0) > 0 ? (
                        <div>
                          <div className="font-bold text-emerald-400">{Number(e.ev ?? e.m_ev).toFixed(2)}</div>
                          <div className="text-[10px] text-slate-400">ROI {Number(e.best_roi ?? 0).toFixed(0)}%</div>
                        </div>
                      ) : <span className="text-slate-500">-</span>}
                    </td>
                    <td className="p-3 text-right font-mono whitespace-nowrap">
                      {Number(e.base_ability ?? 0) > 0 ? (
                        <span className="font-bold text-sky-300">{Number(e.base_ability).toFixed(0)}</span>
                      ) : <span className="text-slate-500">-</span>}
                    </td>
                    <td className="p-3 text-right font-mono whitespace-nowrap">
                      {Number(e.m_score ?? 0) > 0 ? (
                        <span className="font-bold text-amber-300">{Number(e.m_score).toFixed(1)}</span>
                      ) : <span className="text-slate-500">-</span>}
                    </td>
                    <td className="p-2 md:p-3 text-xs text-slate-300 max-w-xs">{e.factor_text || e.reason || "-"}</td>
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