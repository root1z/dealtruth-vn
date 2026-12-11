import { App } from "./App";
import { ThemeProvider } from "./theme";
import "./styles.css";

export default function OpsEntry() {
  return (
    <ThemeProvider>
      <App />
    </ThemeProvider>
  );
}
