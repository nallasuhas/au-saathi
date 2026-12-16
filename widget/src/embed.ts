// Entry for the script tag: reads the data attributes of its own tag.
import { mount } from "./index.js";
import type { LangChoice } from "./widget.js";

const data = (document.currentScript as HTMLScriptElement | null)?.dataset;

if (!data?.api || !data.siteKey) {
  console.error("AU Saathi: the script tag needs data-api and data-site-key");
} else {
  const start = () =>
    mount({
      api: data.api!,
      siteKey: data.siteKey!,
      position: data.position === "bottom-left" ? "bottom-left" : "bottom-right",
      ...(data.primaryColor ? { primaryColor: data.primaryColor } : {}),
      lang: (["en", "hi", "hinglish"].includes(data.lang ?? "") ? data.lang : "auto") as LangChoice,
    });
  if (document.body) start();
  else addEventListener("DOMContentLoaded", start);
}
