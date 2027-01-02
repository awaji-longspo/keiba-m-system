import "./globals.css";
import Header from "@/components/Header";
import BottomNav from "@/components/BottomNav";

export const metadata = {
  title: "Keiba M-Law System",
  description: "AI-driven betting system based on M-Law and Expected Value.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="ja">
            <head>
        <meta httpEquiv="Cache-Control" content="no-cache, no-store, must-revalidate" />
        <meta httpEquiv="Pragma" content="no-cache" />
        <meta httpEquiv="Expires" content="0" />
      </head>
      <body className="flex flex-col min-h-screen pb-16 print:pb-0 bg-slate-900 print:bg-white text-slate-100 print:text-black">
        <script
          dangerouslySetInnerHTML={{
            __html: `
              (function() {
                if (typeof window === 'undefined') return;
                window.addEventListener('error', function(e) {
                  var msg = (e && e.message) || '';
                  var target = e && e.target;
                  var isChunkErr = msg.indexOf('ChunkLoadError') !== -1 || msg.indexOf('Loading chunk') !== -1 ||
                    (target && (target.tagName === 'SCRIPT' || target.tagName === 'LINK'));
                  if (isChunkErr) {
                    var key = 'keiba_chunk_reload_' + window.location.pathname;
                    if (!sessionStorage.getItem(key)) {
                      sessionStorage.setItem(key, '1');
                      if ('caches' in window) {
                        caches.keys().then(function(names) { names.forEach(function(n) { caches.delete(n); }); });
                      }
                      window.location.reload();
                    }
                  }
                }, true);
              })();
            `,
          }}
        />
        <div className="print:hidden" data-chrome="header"><Header /></div>
        <main className="flex-grow p-4 print:p-0">{children}</main>
        <div className="print:hidden" data-chrome="nav"><BottomNav /></div>
      <script dangerouslySetInnerHTML={{ __html: `if (location.pathname.indexOf("/awaji-room") !== -1) {  var s = document.createElement("style");  s.textContent = "[data-chrome=header],[data-chrome=nav]{display:none!important}";  document.head.appendChild(s);}` }} /></body>
    </html>
  );
}