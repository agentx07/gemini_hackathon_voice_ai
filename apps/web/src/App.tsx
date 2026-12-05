import { ErpScreen } from "./erp/ErpScreen";
import { ManagerScreen } from "./manager/ManagerScreen";
import { ShopScreen } from "./shop/ShopScreen";

export function App() {
  const path = window.location.pathname;
  if (path.startsWith("/erp")) return <ErpScreen />;
  if (path.startsWith("/manager")) return <ManagerScreen />;
  return <ShopScreen />;
}
