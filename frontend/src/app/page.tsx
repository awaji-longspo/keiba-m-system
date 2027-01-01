"use client";
import { shortenRaceName } from "@/lib/raceName";
import React, { useEffect, useState } from "react";
import Link from "next/link";
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer } from "recharts";
import { TrendingUp, TrendingDown, Activity, Clock, CheckCircle2, XCircle, Hourglass, RefreshCw, ChevronDown, ChevronUp } from "lucide-react";

function getTargetRaceDate(dates: string[]): string {
  if (!dates || dates.length === 0) return "";
  const sorted = Array.from(new Set(dates.map((d) => String(d || "").slice(0, 10)).filter(Boolean))).sort((a, b) => b.localeCompare(a));
  const now = new Date();
  const jst = new Date(now.getTime() + 9 * 3600 * 1000);
  const dow = jst.getUTCDay(); // 0:日, 1:月, 2:火, 3:水, 4:木, 5:金, 6:土
  const fmt = (dt: Date) =>
    `${dt.getUTCFullYear()}-${String(dt.getUTCMonth() + 1).padStart(2, "0")}-${String(dt.getUTCDate()).padStart(2, "0")}`;
  const todayStr = fmt(jst);
  const tmrStr = fmt(new Date(jst.getTime() + 24 * 3600 * 1000));

  // 金曜日は翌日（土曜）をデフォルト選択
  if (dow === 5) {
    if (sorted.includes(tmrStr)) return tmrStr;
    const pastOrToday = sorted.filter((d) => d <= todayStr);
    return pastOrToday[0] || sorted[0] || "";
  }
  // 土曜日・日曜日は当日をデフォルト選択
  if (dow === 6 || dow === 0) {
    if (sorted.includes(todayStr)) return todayStr;
    const past = sorted.filter((d) => d < todayStr);
    return past[0] || sorted[0] || "";
  }
  // 平日（月〜木）はすでに終了した最新開催日をデフォルト選択
  const completed = sorted.filter((d) => d < todayStr);
  return completed[0] || sorted[0] || "";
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

export default function DashboardPage() {
  const [portfolio, setPortfolio] = useState<any>({
    initial_balance: 300000,
    current_balance: 300000,
    net_profit: 0,
    total_bets: 0,
    settled_bets: 0,
    pending_bets: 0,
    win_count: 0,
    win_rate: 0,
    total_stake: 0,
    total_payout: 0,
    roi_pct: 0,
    odds_updated_at: "",
    chart: [{ name: "開始", balance: 100000, profit: 0 }],
    bets: [],
  });
  const [races, setRaces] = useState<any[]>([]);
  const [selectedDate, setSelectedDate] = useState<string>("");
  const [selectedCourse, setSelectedCourse] = useState<string>("ALL");
  const [showAllBets, setShowAllBets] = useState<boolean>(false);
  const [expandedBetIds, setExpandedBetIds] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const toggleBetReason = (id: string) => {
    setExpandedBetIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const loadAll = async () => {
    setRefreshing(true);
    const ts = Date.now();
    const _isStatic = typeof window !== "undefined" && !/localhost|127\.0\.0\.1/.test(window.location.hostname);
    if (_isStatic) {
      try {
        const [pRes, rRes] = await Promise.all([
          fetch(`./data/portfolio.json?t=${ts}`, { cache: "no-store" }),
          fetch(`./data/races.json?t=${ts}`, { cache: "no-store" }),
        ]);
        if (pRes.ok && rRes.ok) {
          const [pData, rData] = await Promise.all([pRes.json(), rRes.json()]);
          setPortfolio(pData);
          if (Array.isArray(rData)) {
            setRaces(rData);
            const recentDates = filterRecentTwoWeeks(rData.map((r: any) => r.date));
            setSelectedDate((prev) => (prev && recentDates.includes(prev) ? prev : getTargetRaceDate(recentDates)));
          }
          setLoading(false);
          setRefreshing(false);
          return;
        }
      } catch (e) {}
    }
    for (const base of ["", "http://localhost:8000"]) {
      try {
        const [pRes, rRes] = await Promise.all([
          fetch(`${base}/api/portfolio?t=${ts}`, { cache: "no-store" }),
          fetch(`${base}/api/races?t=${ts}`, { cache: "no-store" }),
        ]);
        if (pRes.ok && rRes.ok) {
          const pData = await pRes.json();
          const rData = await rRes.json();
          setPortfolio(pData);
          if (Array.isArray(rData)) {
            setRaces(rData);
            const recentDates = filterRecentTwoWeeks(rData.map((r: any) => r.date));
            setSelectedDate((prev) => (prev && recentDates.includes(prev) ? prev : getTargetRaceDate(recentDates)));
          }
          setLoading(false);
          setRefreshing(false);
          return;
        }
      } catch (e) {}
    }
    setLoading(false);
    setRefreshing(false);
  };

  useEffect(() => {
    loadAll();
    const timer = setInterval(loadAll, 30000);
    return () => clearInterval(timer);
  }, []);

  const isPlus = (portfolio.net_profit ?? 0) >= 0;
  const dates = filterRecentTwoWeeks(races.map((r) => r.date));
  const activeDate = selectedDate && dates.includes(selectedDate) ? selectedDate : getTargetRaceDate(dates);
  const courseNameMap: Record<string, string> = {
    Tokyo: "東京", Kyoto: "京都", Hanshin: "阪神", Nakayama: "中山",
    Chukyo: "中京", Kokura: "小倉", Niigata: "新潟", Fukushima: "福島",
    Sapporo: "札幌", Hakodate: "函館"
  };
  const getCourseJp = (r: any) => {
    const raw = String(r?.course || r?.venue || "");
    if (courseNameMap[raw]) return courseNameMap[raw];
    const lbl = String(r?.race_label || r?.title || "");
    for (const jp of Object.values(courseNameMap)) {
      if (lbl.startsWith(jp) || raw.includes(jp)) return jp;
    }
    return raw || "他";
  };
  const dateFilteredRaces = activeDate
    ? races.filter((r: any) => String(r?.date || r?.race_date || "").startsWith(activeDate))
    : races;
  const availableCourses = Array.from(new Set(dateFilteredRaces.map(getCourseJp).filter(Boolean)));
  const activeCourse = selectedCourse !== "ALL" && availableCourses.includes(selectedCourse) ? selectedCourse : "ALL";
  const filteredRaces = activeCourse === "ALL"
    ? dateFilteredRaces
    : dateFilteredRaces.filter((r: any) => getCourseJp(r) === activeCourse);

  const visibleBets = showAllBets ? portfolio.bets : portfolio.bets.slice(0, 5);
  const fmtDateChip = (d: string) => {
    if (d.length < 10) return d;
    const w = ["日", "月", "火", "水", "木", "金", "土"][new Date(d + "T00:00:00").getDay()] || "";
    return `${Number(d.slice(5, 7))}/${Number(d.slice(8, 10))}(${w})`;
  };

  return (
    <div className="space-y-6">
      {/* 運用残高・損益推移 */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="bg-slate-800 p-5 rounded-xl border border-slate-700 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-400">テスト運用残高 (実戦記録)</span>
              <span className="text-xs px-2 py-0.5 rounded bg-emerald-950 text-emerald-400 border border-emerald-800">
                {portfolio.strategy_badge || `${portfolio.rule_version ?? "AXIS_O3_20_MIX3_v1"} / Stage ${portfolio.current_stage ?? 0}`}
              </span>
            </div>
            <div className="text-3xl font-extrabold text-slate-100 mt-2">
              ¥{portfolio.current_balance.toLocaleString()}
            </div>
            <div className={`inline-flex items-center gap-1 text-sm font-bold mt-1 ${isPlus ? "text-emerald-400" : "text-rose-400"}`}>
              {isPlus ? <TrendingUp size={16} /> : <TrendingDown size={16} />}
              {portfolio.net_profit >= 0 ? "+" : ""}¥{portfolio.net_profit.toLocaleString()}
              <span className="text-xs font-normal text-slate-400 ml-1">
                (回収率 {portfolio.roi_pct.toFixed(1)}% / {portfolio.win_count}勝{portfolio.settled_bets - portfolio.win_count}敗)
              </span>
            </div>
          </div>
          <div className="grid grid-cols-3 gap-2 mt-4 pt-3 border-t border-slate-700/70 text-xs">
            <div>
              <div className="text-slate-400">総投資額</div>
              <div className="font-bold text-slate-200">¥{portfolio.total_stake.toLocaleString()}</div>
            </div>
            <div>
              <div className="text-slate-400">総払戻額</div>
              <div className="font-bold text-emerald-300">¥{portfolio.total_payout.toLocaleString()}</div>
            </div>
            <div>
              <div className="text-slate-400">結果待ち</div>
              <div className="font-bold text-amber-300">{portfolio.pending_bets}件</div>
            </div>
          </div>
        </div>

        <div className="lg:col-span-2 bg-slate-800 p-5 rounded-xl border border-slate-700">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-bold text-slate-400">運用残高推移グラフ（初期資金 ¥{(portfolio.initial_balance ?? 300000).toLocaleString()}）</span>
            <span className="text-xs text-slate-500">30秒ごとに画面自動同期</span>
          </div>
          <div className="h-40 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={portfolio.chart}>
                <defs>
                  <linearGradient id="balGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#10b981" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#10b981" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <XAxis dataKey="name" stroke="#64748b" fontSize={11} />
                <YAxis domain={["auto", "auto"]} stroke="#64748b" fontSize={11} width={60} />
                <Tooltip
                  contentStyle={{ backgroundColor: "#1e293b", borderColor: "#334155", color: "#f8fafc" }}
                  formatter={(val: any) => [`¥${Number(val).toLocaleString()}`, "運用残高"]}
                />
                <Area type="monotone" dataKey="balance" stroke="#10b981" strokeWidth={2} fillOpacity={1} fill="url(#balGrad)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* テスト運用投票履歴（③最新5件＋開閉 / ④1行コンパクト＋理由開閉） */}
      <div className="bg-slate-800 p-4 md:p-5 rounded-xl border border-slate-700">
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-sm md:text-base font-bold text-slate-100 flex items-center gap-2">
            <Activity size={18} className="text-emerald-400" />
            テスト運用 投票履歴
          </h2>
          <div className="flex items-center gap-2">
            <span className="text-xs text-slate-400">全 {portfolio.total_bets} 件</span>
            {portfolio.bets.length > 5 && (
              <button
                type="button"
                onClick={() => setShowAllBets(!showAllBets)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-bold bg-slate-700 hover:bg-slate-600 text-slate-200 transition"
              >
                {showAllBets ? (
                  <>折りたたむ <ChevronUp size={14} /></>
                ) : (
                  <>全件表示 ({portfolio.bets.length}) <ChevronDown size={14} /></>
                )}
              </button>
            )}
          </div>
        </div>

        {portfolio.bets.length === 0 ? (
          <div className="text-sm text-slate-400 py-6 text-center bg-slate-900/40 rounded-lg border border-slate-700/50">
            まだテスト投票履歴がありません。発走5分前に厳選GOサインが出ると自動でここに記録・精算されます。
          </div>
        ) : (
          <div className="divide-y divide-slate-700/60 border border-slate-700/70 rounded-lg overflow-hidden bg-slate-900/30">
            {visibleBets.map((b: any) => {
              const bid = String(b.bet_id);
              const isExpanded = !!expandedBetIds[bid];
              const matchedRace = races.find((r: any) => String(r.race_id || r.id) === String(b.race_id));
              const rawLbl = String(b.race_label || "").replace(/^\d{1,2}\/\d{1,2}\([^)]+\)\s*/, "").trim();
              const fullRaceTitle = matchedRace?.name || rawLbl || b.race_label || String(b.race_id || "");
              return (
                <div
                  key={bid}
                  onClick={() => toggleBetReason(bid)}
                  className="px-3 py-2 hover:bg-slate-700/30 cursor-pointer transition select-none"
                >
                  {/* 1行コンパクト表示 */}
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <div className="flex items-center gap-1.5 min-w-0 flex-1">
                      {b.status === "WIN" && (
                        <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-emerald-950/90 text-emerald-400 border border-emerald-700/60 font-bold shrink-0">
                          <CheckCircle2 size={12} /> {b.finish_rank}着
                        </span>
                      )}
                      {b.status === "LOSE" && (
                        <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-rose-950/80 text-rose-400 border border-rose-800/60 font-bold shrink-0">
                          <XCircle size={12} /> {b.finish_rank}着
                        </span>
                      )}
                      {b.status === "PENDING" && (
                        <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-amber-950/80 text-amber-300 border border-amber-700/60 font-bold shrink-0">
                          <Hourglass size={12} /> 待
                        </span>
                      )}
                      <span className="text-sky-300 font-semibold shrink-0">{fullRaceTitle}</span>
                      <span className="font-bold text-slate-100 truncate">
                        {b.horse_num}番 {b.horse_name}
                      </span>
                      <span className="text-amber-300/90 shrink-0 hidden sm:inline">
                        {Number(b.odds || 0).toFixed(1)}倍
                      </span>
                    </div>

                    <div className="flex items-center gap-2 shrink-0 font-mono">
                      <span className="text-slate-400 hidden md:inline">¥{Number(b.stake || 0).toLocaleString()}</span>
                      <span
                        className={`font-bold ${
                          b.status === "PENDING"
                            ? "text-slate-300"
                            : b.profit >= 0
                            ? "text-emerald-400"
                            : "text-rose-400"
                        }`}
                      >
                        {b.status === "PENDING"
                          ? `¥${Number(b.stake || 0).toLocaleString()}`
                          : `${b.profit >= 0 ? "+" : ""}¥${Number(b.profit || 0).toLocaleString()}`}
                      </span>
                      {isExpanded ? (
                        <ChevronUp size={13} className="text-slate-400" />
                      ) : (
                        <ChevronDown size={13} className="text-slate-500" />
                      )}
                    </div>
                  </div>

                  {/* 根拠ファクター（1行省略 → タップで全文展開） */}
                  {b.reason && (
                    <div
                      className={`mt-1 text-[11px] text-slate-400 ${
                        isExpanded ? "whitespace-normal text-slate-200 bg-slate-800/80 p-2 rounded mt-1.5" : "truncate"
                      }`}
                    >
                      {isExpanded && (
                        <div className="text-[11px] text-slate-400 mb-1">
                          {b.race_date} {fullRaceTitle} ｜ 単勝 {Number(b.odds || 0).toFixed(1)}倍 (EV {Number(b.ev || 0).toFixed(2)}) ｜ 投資 ¥{Number(b.stake || 0).toLocaleString()} → 払戻 ¥{Number(b.payout || 0).toLocaleString()}
                        </div>
                      )}
                      {b.reason}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* 開催レース一覧 */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-col gap-2 w-full">
            <h2 className="text-lg font-bold text-slate-100">開催レース一覧</h2>
            <div className="flex gap-2 overflow-x-auto pb-1">
              {[...dates].sort((a, b) => b.localeCompare(a)).map((dt) => (
                <button
                  key={dt}
                  onClick={() => setSelectedDate(dt)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-bold border whitespace-nowrap transition ${
                    activeDate === dt
                      ? "bg-emerald-600 border-emerald-500 text-white"
                      : "bg-slate-800 border-slate-700 text-slate-300 hover:bg-slate-700"
                  }`}
                >
                  {fmtDateChip(dt)} ({races.filter((r) => String(r.date || "").startsWith(dt)).length}R)
                </button>
              ))}
            </div>

            <div className="mt-1 mb-2 flex items-center gap-1.5 overflow-x-auto pb-1">
              <button
                type="button"
                onClick={() => setSelectedCourse("ALL")}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold whitespace-nowrap transition ${
                  activeCourse === "ALL"
                    ? "bg-sky-600 text-white shadow ring-1 ring-sky-400"
                    : "bg-slate-800/90 text-slate-300 hover:bg-slate-700 border border-slate-700"
                }`}
              >
                全場 ({dateFilteredRaces.length})
              </button>
              {availableCourses.map((c) => {
                const isSel = activeCourse === c;
                const cnt = dateFilteredRaces.filter((r: any) => getCourseJp(r) === c).length;
                return (
                  <button
                    key={c}
                    type="button"
                    onClick={() => setSelectedCourse(c)}
                    className={`px-3 py-1.5 rounded-lg text-xs font-bold whitespace-nowrap transition ${
                      isSel
                        ? "bg-sky-600 text-white shadow ring-1 ring-sky-400"
                        : "bg-slate-800/90 text-slate-300 hover:bg-slate-700 border border-slate-700"
                    }`}
                  >
                    {c} ({cnt})
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex items-center gap-2 text-xs bg-slate-800/90 border border-slate-700 px-3 py-1.5 rounded-lg">
            <span className="inline-block w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
            <span className="text-slate-400">オッズ最終更新:</span>
            <span className="font-mono font-bold text-emerald-300">
              {portfolio.odds_updated_at || "未取得"}
            </span>
            <button
              onClick={loadAll}
              title="最新情報を再読込"
              className="ml-1 p-1 rounded hover:bg-slate-700 text-slate-300 transition"
            >
              <RefreshCw size={13} className={refreshing ? "animate-spin text-emerald-400" : ""} />
            </button>
          </div>
        </div>

        {loading ? (
          <div className="p-8 text-center text-slate-400 animate-pulse">読み込み中...</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {filteredRaces.map((race) => (
              <Link
                key={race.id}
                href={`/races/${race.id}`}
                className={`block p-4 rounded-xl border transition ${
                  race.active
                    ? "bg-slate-800 border-slate-700 hover:border-emerald-500/60"
                    : "bg-slate-800/50 border-slate-800 hover:border-slate-700"
                }`}
              >
                <div className="flex items-center justify-between text-xs text-slate-400 mb-1">
                  <span className="inline-flex items-center gap-1">
                    <Clock size={12} /> {race.post_time || race.time}
                  </span>
                  <span>{race.class} {race.pace_label && <span className="ml-2 text-xs px-2 py-0.5 rounded bg-slate-700 text-sky-300 font-bold">{race.pace_label}</span>}</span>
                </div>
                {(() => {
                  const { cleanStatus, headCount } = normalizeStatusAndCount(race);
                  const hasFire = Boolean(race.has_pick || (Array.isArray(race.pick_horses) && race.pick_horses.length > 0));
                  return (
                    <>
                      <div className="font-bold text-slate-100 text-base mb-2">
                        {shortenRaceName(race.name)}
                        {headCount > 0 && <span className="ml-1.5 text-xs font-normal text-slate-400">({headCount}頭)</span>}
                      </div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className={`text-xs font-bold px-2 py-0.5 rounded ${
                          cleanStatus === "確定"
                            ? "bg-amber-500/20 text-amber-300 border border-amber-500/40"
                            : cleanStatus === "最終結論"
                            ? "bg-sky-500/20 text-sky-300 border border-sky-500/40"
                            : race.active
                            ? "bg-emerald-950/70 text-emerald-400 border border-emerald-700/50"
                            : "bg-slate-700/60 text-slate-400"
                        }`}>
                          {cleanStatus}
                        </span>
                        {hasFire && (
                          <span
                            title={Array.isArray(race.pick_horses) ? race.pick_horses.join(" / ") : "本命選出あり"}
                            className="inline-flex items-center gap-0.5 px-2 py-0.5 rounded bg-amber-500/20 border border-amber-400/70 text-amber-300 text-xs font-extrabold shadow-sm"
                          >
                            🔥 本命あり{Array.isArray(race.pick_horses) && race.pick_horses.length > 0 ? ` ${race.pick_horses.join(" / ")}` : ""}
                          </span>
                        )}
                      </div>
                    </>
                  );
                })()}
              </Link>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

