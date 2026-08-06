import type { NextConfig } from "next";

const nextConfig: NextConfig = {
    reactCompiler: true,
    turbopack: {
        root: __dirname,
    },
    skipTrailingSlashRedirect: true,
};

export default nextConfig;
