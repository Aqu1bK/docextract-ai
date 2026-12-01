import type { NextConfig } from 'next';

const nextConfig: NextConfig = {
  output: 'standalone',
  // API_URL is server-only (not NEXT_PUBLIC_*), so Next.js needs to
  // know it's allowed to read it during SSR. Without this, the env
  // var would be undefined at runtime in the Docker container.
  experimental: {
    serverActions: {
      allowedOrigins: ['localhost:3000'],
    },
  },
};

export default nextConfig;