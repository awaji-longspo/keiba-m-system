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
};

function resolveCourseMeta(course: string, distance: number, surface: string): CourseMeta {
  const c = course || "";
  if (c.includes("中山") && distance === 2500) {
    return {
      label: `中山 ${surface || "芝"}2500m`,
      turn: "右・内回り",
      straight: "直線 310m",
      slope: "急坂あり",
      path: "M 45 55 L 155 55 C 190 55 195 25 160 20 L 50 20 C 15 20 15 55 45 55 Z",
      startX: 112,
      startY: 20,
    };
  }
  if (c.includes("東京") && distance === 2400) {
    return {
      label: `東京 ${surface || "芝"}2400m`,
      turn: "左・大回り",
      straight: "直線 525.9m",
      slope: "だんだん坂",
      path: "M 35 60 L 165 60 C 195 60 195 20 165 20 L 35 20 C 10 20 10 60 35 60 Z",
      startX: 120,
      startY: 60,
    };
  }
  if (c.includes("阪神") && distance === 1600) {
    return {
      label: `阪神 ${surface || "芝"}1600m`,
      turn: "右・外回り",
      straight: "直線 473.6m",
      slope: "急坂あり",
      path: "M 40 58 L 165 58 C 195 58 195 18 165 18 L 45 18 C 12 18 12 58 40 58 Z",
      startX: 72,
      startY: 18,
    };
  }
  if (c.includes("京都") && distance === 3000) {
    return {
      label: `京都 ${surface || "芝"}3000m`,
      turn: "右・外回り",
      straight: "直線 403.7m",
      slope: "3角坂",
      path: "M 40 58 L 162 58 C 192 58 192 18 162 18 L 40 18 C 12 18 12 58 40 58 Z",
      startX: 150,
      startY: 18,
    };
  }
  const isLeft = c.includes("東京") || c.includes("中京") || c.includes("新潟");
  return {
    label: `${c || "コース"} ${surface || ""}${distance ? `${distance}m` : ""}`.trim(),
    turn: isLeft ? "左回り" : "右回り",
    straight: "標準レイアウト",
    slope: c.includes("中山") || c.includes("阪神") || c.includes("中京") ? "急坂あり" : "平坦〜緩坂",
    path: "M 42 56 L 158 56 C 190 56 190 22 158 22 L 42 22 C 12 22 12 56 42 56 Z",
    startX: 98,
    startY: 22,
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
        <text x={meta.startX} y={meta.startY - 7} textAnchor="middle" fontSize="8" className="fill-rose-300 print:fill-black font-bold">
          S
        </text>
        <line x1="65" y1="50" x2="65" y2="62" strokeWidth="2" className="stroke-amber-400 print:stroke-black" />
        <text x="65" y="72" textAnchor="middle" fontSize="7" className="fill-amber-300 print:fill-black">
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
