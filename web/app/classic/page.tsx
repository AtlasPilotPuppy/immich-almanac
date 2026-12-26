"use client";
import { useEffect } from "react";
import { leave } from "@/lib/api";

const NOW: Record<string, string> = { quality: "rate", everyone: "settings", home: "" };

/** Addresses of the page before this one, as somebody may have kept them. */
export default function Moved() {
  useEffect(() => { const k = location.hash.slice(1); leave(`/${NOW[k] ?? (/^[a-z]+$/.test(k) ? k : "")}`); }, []);
  return null;
}
