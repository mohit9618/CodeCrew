const backend = process.env.BACKEND_URL || "http://127.0.0.1:8000";

// The browser calls /api/..., and Next.js forwards it to FastAPI.
// This avoids CORS settings on the backend.
const nextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/:path*` }];
  },
};

export default nextConfig;