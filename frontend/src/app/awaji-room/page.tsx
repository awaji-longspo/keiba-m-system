import type { Metadata } from "next";
import AwajiRoomClient from "./AwajiRoomClient";

export const metadata: Metadata = {
  title: "Awaji'sRoom",
  description: "アワジの部屋 公開レースカルテ",
};

export default function AwajiRoomPage() {
  return (
    <main className="min-h-screen bg-slate-950 text-slate-100">
      <AwajiRoomClient />
    </main>
  );
}