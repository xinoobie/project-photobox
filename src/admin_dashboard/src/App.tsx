import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import Dashboard from "./pages/Dashboard";
import Transactions from "./pages/Transactions";
import Sessions from "./pages/Sessions";
import Packages from "./pages/Packages";
import Hardware from "./pages/Hardware";
import Storage from "./pages/Storage";
import Analytics from "./pages/Analytics";
import Vouchers from "./pages/Vouchers";
import Delivery from "./pages/Delivery";
import Login from "./pages/Login";
import Users from "./pages/Users";
import Settings from "./pages/Settings";
import Printing from "./pages/Printing";

function Protected() {
  const token = localStorage.getItem("admin_token");
  if (!token) return <Navigate to="/login" replace />;
  return <Layout />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<Protected />}>
        <Route index element={<Dashboard />} />
        <Route path="transactions" element={<Transactions />} />
        <Route path="sessions" element={<Sessions />} />
        <Route path="packages" element={<Packages />} />
        <Route path="hardware" element={<Hardware />} />
        <Route path="storage" element={<Storage />} />
        <Route path="analytics" element={<Analytics />} />
        <Route path="vouchers" element={<Vouchers />} />
        <Route path="delivery" element={<Delivery />} />
        <Route path="users" element={<Users />} />
        <Route path="settings" element={<Settings />} />
        <Route path="printing" element={<Printing />} />
      </Route>
      <Route path="*" element={<Dashboard />} />
    </Routes>
  );
}
