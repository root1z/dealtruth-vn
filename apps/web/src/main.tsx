import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import PreviewApp from "./preview/PreviewApp";

const LazyOpsEntry = lazy(() => import("./OpsEntry"));

const isOpsRoute =
  typeof window !== "undefined" && window.location.pathname.startsWith("/ops");

if (typeof document !== "undefined" && !isOpsRoute) {
  document.documentElement.setAttribute("data-dt-surface", "preview");
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {isOpsRoute ? (
      <Suspense
        fallback={
          <div style={{ padding: 28, fontFamily: "Be Vietnam Pro, system-ui, sans-serif", color: "#5b6472" }}>
            Đang tải trang quản trị...
          </div>
        }
      >
        <LazyOpsEntry />
      </Suspense>
    ) : (
      <PreviewApp />
    )}
  </StrictMode>
);
