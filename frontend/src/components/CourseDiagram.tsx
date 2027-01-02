"use client";

import React from "react";

type Props = {
  raceName?: string;
  course?: string;
  distance?: number;
  surface?: string;
};

type CourseMeta = {
  label: string;
  turn: string;
  straight: string;
  slope: string;
  path: string;
  startX: number;
  startY: number;
  goalX: number;
  goalY: number;
};

function normalizeVenue(raw: string): string {
  const s = (raw || "").toLowerCase();
  if (s.includes("中山") || s.includes("nakayama")) return "中山";
  if (s.includes("京都") || s.includes("kyoto")) return "京都";
  if (s.includes("東京") || s.includes("tokyo")) return "東京";
  if (s.includes("阪神") || s.includes("hanshin")) return "阪神";
  if (s.includes("中京") || s.includes("chukyo")) return "中京";
  if (s.includes("新潟") || s.includes("niigata")) return "新潟";
  if (s.includes("小倉") || s.includes("kokura")) return "小倉";
  if (s.includes("福島") || s.includes("fukushima")) return "福島";
  if (s.includes("札幌") || s.includes("sapporo")) return "札幌";
  if (s.includes("函館") || s.includes("hakodate")) return "函館";
  return raw || "コース";
}

function normalizeSurface(raw: string, courseRaw: string): string {
  const s = `${raw || ""} ${courseRaw || ""}`.toLowerCase();
  if (s.includes("ダ") || s.includes("dirt")) return "ダ";
  return "芝";
}

function resolveCourseMeta(course: string, distance: number, surface: string): CourseMeta {
  const venue = normalizeVenue(course);
  const surf = normalizeSurface(surface, course);
  const dist = distance || Number((String(course || "").match(/\d{4}/) || ["0"])[0]) || 0;
  const key = `${venue}-${surf}-${dist}`;

  const presets: Record<string, Omit<CourseMeta, "label">> = {
    // 中山（右・ゴールは正面直線左寄り x=65, y=56）
    "中山-芝-2000": {
      turn: "右・内回り",
      straight: "直線 310m",
      slope: "急坂2回",
      path: "M 45 56 L 155 56 C 188 56 190 22 158 22 L 48 22 C 16 22 16 56 45 56 Z",
      startX: 118,
      startY: 56,
      goalX: 65,
      goalY: 56,
    },
    "中山-芝-2500": {
      turn: "右・内回り",
      straight: "直線 310m",
      slope: "急坂2回",
      path: "M 45 55 L 155 55 C 190 55 195 25 160 20 L 50 20 C 15 20 15 55 45 55 Z",
      startX: 112,
      startY: 20,
      goalX: 65,
      goalY: 55,
    },
    "中山-芝-1800": {
      turn: "右・内回り",
      straight: "直線 310m",
      slope: "急坂2回",
      path: "M 45 56 L 155 56 C 188 56 190 22 158 22 L 48 22 C 16 22 16 56 45 56 Z",
      startX: 98,
      startY: 56,
      goalX: 65,
      goalY: 56,
    },
    "中山-芝-1600": {
      turn: "右・外回り",
      straight: "直線 310m",
      slope: "急坂あり",
      path: "M 42 56 L 158 56 C 192 56 192 20 158 20 L 42 20 C 14 20 14 56 42 56 Z",
      startX: 158,
      startY: 20,
      goalX: 65,
      goalY: 56,
    },
    "中山-ダ-1800": {
      turn: "右・ダート",
      straight: "直線 308m",
      slope: "急坂2回",
      path: "M 45 56 L 155 56 C 188 56 190 22 158 22 L 48 22 C 16 22 16 56 45 56 Z",
      startX: 102,
      startY: 56,
      goalX: 65,
      goalY: 56,
    },
    // 京都（右）
    "京都-芝-1600": {
      turn: "右・外回り",
      straight: "直線 403.7m",
      slope: "3角坂→平坦",
      path: "M 40 58 L 162 58 C 192 58 192 18 162 18 L 40 18 C 12 18 12 58 40 58 Z",
      startX: 142,
      startY: 18,
      goalX: 62,
      goalY: 58,
    },
    "京都-芝-2000": {
      turn: "右・内回り",
      straight: "直線 328.4m",
      slope: "3角坂→平坦",
      path: "M 42 56 L 158 56 C 188 56 188 22 158 22 L 42 22 C 14 22 14 56 42 56 Z",
      startX: 108,
      startY: 56,
      goalX: 62,
      goalY: 56,
    },
    "京都-芝-2200": {
      turn: "右・外回り",
      straight: "直線 403.7m",
      slope: "3角坂→平坦",
      path: "M 40 58 L 162 58 C 192 58 192 18 162 18 L 40 18 C 12 18 12 58 40 58 Z",
      startX: 120,
      startY: 58,
      goalX: 62,
      goalY: 58,
    },
    "京都-芝-3000": {
      turn: "右・外回り",
      straight: "直線 403.7m",
      slope: "3角坂",
      path: "M 40 58 L 162 58 C 192 58 192 18 162 18 L 40 18 C 12 18 12 58 40 58 Z",
      startX: 150,
      startY: 18,
      goalX: 62,
      goalY: 58,
    },
    // 東京（左・ゴールは正面直線右側寄り x=145）
    "東京-芝-2400": {
      turn: "左・大回り",
      straight: "直線 525.9m",
      slope: "だんだん坂",
      path: "M 35 60 L 165 60 C 195 60 195 20 165 20 L 35 20 C 10 20 10 60 35 60 Z",
      startX: 120,
      startY: 60,
      goalX: 145,
      goalY: 60,
    },
    "東京-芝-2000": {
      turn: "左・大回り",
      straight: "直線 525.9m",
      slope: "だんだん坂",
      path: "M 35 60 L 165 60 C 195 60 195 20 165 20 L 35 20 C 10 20 10 60 35 60 Z",
      startX: 170,
      startY: 20,
      goalX: 145,
      goalY: 60,
    },
    "東京-芝-1600": {
      turn: "左・大回り",
      straight: "直線 525.9m",
      slope: "だんだん坂",
      path: "M 35 60 L 165 60 C 195 60 195 20 165 20 L 35 20 C 10 20 10 60 35 60 Z",
      startX: 148,
      startY: 20,
      goalX: 145,
      goalY: 60,
    },
    // 阪神（右）
    "阪神-芝-1600": {
      turn: "右・外回り",
      straight: "直線 473.6m",
      slope: "急坂あり",
      path: "M 40 58 L 165 58 C 195 58 195 18 165 18 L 45 18 C 12 18 12 58 40 58 Z",
      startX: 72,
      startY: 18,
      goalX: 65,
      goalY: 58,
    },
    "阪神-芝-2000": {
      turn: "右・内回り",
      straight: "直線 356.5m",
      slope: "急坂あり",
      path: "M 42 56 L 158 56 C 188 56 188 22 158 22 L 42 22 C 14 22 14 56 42 56 Z",
      startX: 108,
      startY: 56,
      goalX: 65,
      goalY: 56,
    },
    // 中京（左）
    "中京-ダ-1800": {
      turn: "左・ダート",
      straight: "直線 410.7m",
      slope: "急坂あり",
      path: "M 40 58 L 160 58 C 190 58 190 22 160 22 L 40 22 C 12 22 12 58 40 58 Z",
      startX: 100,
      startY: 58,
      goalX: 142,
      goalY: 58,
    },
    "中京-芝-2000": {
      turn: "左・芝",
      straight: "直線 412.5m",
      slope: "急坂あり",
      path: "M 40 58 L 160 58 C 190 58 190 22 160 22 L 40 22 C 12 22 12 58 40 58 Z",
      startX: 92,
      startY: 58,
      goalX: 142,
      goalY: 58,
    },
  };

  if (presets[key]) {
    return {
      label: `${venue} ${surf}${dist}m`,
      ...presets[key],
    };
  }

  const isLeft = venue === "東京" || venue === "中京" || venue === "新潟";
  const hasSlope = venue === "中山" || venue === "阪神" || venue === "中京";
  return {
    label: `${venue} ${surf}${dist ? `${dist}m` : ""}`.trim(),
    turn: isLeft ? "左回り" : "右回り",
    straight: "標準レイアウト",
    slope: hasSlope ? "急坂あり" : "平坦〜緩坂",
    path: "M 42 56 L 158 56 C 190 56 190 22 158 22 L 42 22 C 12 22 12 56 42 56 Z",
    startX: isLeft ? 110 : 98,
    startY: 22,
    goalX: isLeft ? 142 : 65,
    goalY: 56,
  };
}

export default function CourseDiagram({ raceName, course = "", distance = 0, surface = "芝" }: Props) {
  const meta = resolveCourseMeta(course, distance, surface);
  return (
    <div className="shrink-0 bg-slate-900/70 border border-slate-700/80 rounded-lg px-3 py-2 w-[210px] print:bg-white print:border-slate-400">
      <div className="flex items-center justify-between text-[10px] font-bold text-slate-200 print:text-black mb-1">
        <span>{meta.label || raceName}</span>
        <span className="text-amber-300 print:text-slate-700">{meta.turn}</span>
      </div>
      <svg viewBox="0 0 210 76" className="w-full h-[64px]" aria-label={meta.label}>
        <path
          d={meta.path}
          fill="none"
          stroke="currentColor"
          strokeWidth="3"
          className="text-slate-300 print:text-black"
        />
        <circle cx={meta.startX} cy={meta.startY} r="4.5" className="fill-rose-500 print:fill-black" />
        <text
          x={meta.startX}
          y={meta.startY <= 30 ? meta.startY - 7 : meta.startY + 13}
          textAnchor="middle"
          fontSize="8"
          className="fill-rose-300 print:fill-black font-bold"
        >
          S
        </text>
        <line
          x1={meta.goalX}
          y1={meta.goalY - 6}
          x2={meta.goalX}
          y2={meta.goalY + 6}
          strokeWidth="2"
          className="stroke-amber-400 print:stroke-black"
        />
        <text x={meta.goalX} y={meta.goalY + 16} textAnchor="middle" fontSize="7" className="fill-amber-300 print:fill-black">
          G
        </text>
      </svg>
      <div className="flex items-center justify-between text-[9px] text-slate-400 print:text-slate-700 mt-0.5">
        <span>{meta.straight}</span>
        <span>{meta.slope}</span>
      </div>
    </div>
  );
}