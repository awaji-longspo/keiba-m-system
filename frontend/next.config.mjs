/** @type {import('next').NextConfig} */
const isGhPages =
  process.env.DEPLOY_TARGET === "gh-pages" ||
  process.env.NEXT_PUBLIC_DEPLOY_TARGET === "gh-pages" ||
  process.env.STATIC_EXPORT === "1";

const nextConfig = {
  ...(isGhPages ? { output: "export" } : { distDir: ".next-local" }),
  basePath: isGhPages ? "/keiba-m-system" : "",
  assetPrefix: isGhPages ? "/keiba-m-system/" : "",
  trailingSlash: isGhPages ? true : false,
  images: { unoptimized: true },
  generateBuildId: async () => `build-${Date.now()}`,
  ...(!isGhPages
    ? {
        async rewrites() {
          return [
            {
              source: "/api/:path*",
              destination: "http://127.0.0.1:8000/api/:path*",
            },
          ];
        },
      }
    : {}),
};

export default nextConfig;
