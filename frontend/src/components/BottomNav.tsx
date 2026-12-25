"use client";
import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Home, Flag, FileSpreadsheet, FlaskConical } from "lucide-react";

export default function BottomNav() {
  const pathname = usePathname();

  const navs = [
    { name: "ホーム", path: "/", icon: Home },
    { name: "レース一覧", path: "/races", icon: Flag },
    { name: "アワジの部屋", path: "/karte", icon: FileSpreadsheet },
    { name: "分析ラボ", path: "/lab", icon: FlaskConical },
  ];

  return (
    <nav className="fixed bottom-0 w-full bg-slate-800 border-t border-slate-700 flex justify-around items-center h-16 z-50 pb-safe">
      {navs.map((nav) => {
        const active = pathname === nav.path || (nav.path !== "/" && pathname.startsWith(nav.path));
        return (
          <Link href={nav.path} key={nav.name} className={`flex flex-col items-center justify-center w-full h-full ${active ? "text-blue-400" : "text-slate-400"}`}>
            <nav.icon size={22} />
            <span className="text-xs mt-1 font-medium">{nav.name}</span>
          </Link>
        );
      })}
    </nav>
  );
}
