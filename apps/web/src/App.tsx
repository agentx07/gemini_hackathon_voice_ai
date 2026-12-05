import { ErpScreen } from "./erp/ErpScreen";
import { ShopScreen } from "./shop/ShopScreen";

export function App() {
  const path = window.location.pathname;
  if (path.startsWith("/erp") || path.startsWith("/manager")) return <ErpScreen />;
  return <ShopScreen />;
}
