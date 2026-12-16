import { AuSaathiWidget, type WidgetOptions } from "./widget.js";

export { AuSaathiWidget };
export type { LangChoice, WidgetOptions } from "./widget.js";

const TAG = "au-saathi-widget";

/** Add the assistant to the page. Remove the returned element to take it away. */
export function mount(options: WidgetOptions, parent: HTMLElement = document.body): AuSaathiWidget {
  if (!customElements.get(TAG)) customElements.define(TAG, AuSaathiWidget);
  const widget = document.createElement(TAG) as AuSaathiWidget;
  Object.assign(widget, options);
  return parent.appendChild(widget);
}

declare global {
  interface HTMLElementTagNameMap {
    "au-saathi-widget": AuSaathiWidget;
  }
}
