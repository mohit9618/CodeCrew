// Locally this is FastAPI on your machine. On Vercel, set BACKEND_URL to the
// Render address. It is read at build time, so redeploy after changing it.
const backend = (process.env.BACKEND_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

// The browser calls /api/..., and Next.js forwards it to FastAPI.
// This avoids CORS settings on the backend.
const nextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/:path*` }];
  },
};

export default nextConfig;