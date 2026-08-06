import "dotenv/config";
import express from "express";
import cors from "cors";
import helmet from "helmet";
import rateLimit from "express-rate-limit";
import { chatRouter } from "./routes/chat";

export const app = express();
const isProduction = process.env.NODE_ENV === "production";

// Ceiling for JSON API requests. This backend has no file upload, so one
// limit for everything is fine.
const JSON_BODY_LIMIT = "2mb";

app.disable("x-powered-by");
app.set("trust proxy", 1);

app.use(
  helmet({
    contentSecurityPolicy: {
      directives: {
        defaultSrc: ["'none'"],
        baseUri: ["'none'"],
        frameAncestors: ["'none'"],
      },
    },
    crossOriginEmbedderPolicy: false,
    hsts: isProduction
      ? { maxAge: 15552000, includeSubDomains: true }
      : false,
    referrerPolicy: { policy: "no-referrer" },
  }),
);

// Single local user, no real deployment target — the actual recurring
// failure mode in dev is Next getting bumped off 3000 onto some other port
// because a stray process is still holding it, which breaks an exact-origin
// allowlist every time. Accept any localhost/127.0.0.1 origin regardless of
// port; FRONTEND_URL, if set, is an additional explicit allow (e.g. for a
// non-default host in a real deployment).
const explicitAllowedOrigin = process.env.FRONTEND_URL?.trim();
const LOCALHOST_ORIGIN_RE = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/;

app.use(
  cors({
    origin: (origin, callback) => {
      const allowed =
        !origin ||
        LOCALHOST_ORIGIN_RE.test(origin) ||
        origin === explicitAllowedOrigin;
      callback(null, allowed);
    },
    credentials: true,
    allowedHeaders: ["Content-Type"],
    methods: ["GET", "POST", "OPTIONS"],
  }),
);

// Single-user local tool, no accounts — a coarse rate limit is just a
// sanity backstop against a runaway client, not real abuse protection.
app.use(
  rateLimit({
    windowMs: 15 * 60 * 1000,
    max: 120,
    standardHeaders: true,
    legacyHeaders: false,
    skip: (req) => req.method === "OPTIONS",
  }),
);

app.use(express.json({ limit: JSON_BODY_LIMIT }));

app.use("/chat", chatRouter);

app.get("/health", (_req, res) => res.json({ ok: true }));
