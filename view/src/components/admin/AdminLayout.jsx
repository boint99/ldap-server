import { useState } from "react";
import { Layout, Menu, Button, Typography, Grid } from "antd";
import {
  DashboardOutlined,
  TeamOutlined,
  FileTextOutlined,
  SettingOutlined,
  LogoutOutlined,
} from "@ant-design/icons";
import { Outlet, useNavigate, useLocation } from "react-router-dom";
import { useSelector, useDispatch } from "react-redux";
import { api } from "../../utils/api";
import { clearAuth } from "../../store/authSlice";

const { Header, Sider, Content } = Layout;
const { useBreakpoint } = Grid;

const ITEMS = [
  { key: "/admin/dashboard", icon: <DashboardOutlined />, label: "Tổng quan" },
  { key: "/admin/users", icon: <TeamOutlined />, label: "Người dùng AD" },
  { key: "/admin/logs", icon: <FileTextOutlined />, label: "Lịch sử reset" },
  { key: "/admin/settings", icon: <SettingOutlined />, label: "Cài đặt" },
];

export default function AdminLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const dispatch = useDispatch();
  const user = useSelector((s) => s.auth.user);
  const screens = useBreakpoint();
  const [collapsed, setCollapsed] = useState(false);

  const logout = async () => {
    await api.post("/api/admin/logout", {});
    dispatch(clearAuth());
    navigate("/admin/login", { replace: true });
  };

  return (
    <Layout style={{ minHeight: "100vh" }}>
      <Sider
        breakpoint="lg"
        collapsedWidth={screens.xs ? 0 : 80}
        collapsible
        collapsed={collapsed}
        onCollapse={setCollapsed}
        theme="dark"
      >
        <div
          style={{
            height: 56,
            display: "flex",
            alignItems: "center",
            gap: 8,
            padding: "0 16px",
            color: "#fff",
            fontWeight: 700,
          }}
        >
          <img src="/images/logo.png" alt="logo" style={{ height: 28 }} />
          {!collapsed && <span>AD Admin</span>}
        </div>
        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={[location.pathname]}
          items={ITEMS}
          onClick={({ key }) => navigate(key)}
        />
      </Sider>
      <Layout>
        <Header
          style={{
            background: "#fff",
            padding: "0 20px",
            display: "flex",
            alignItems: "center",
            justifyContent: "flex-end",
            gap: 16,
            boxShadow: "0 1px 4px rgba(0,0,0,0.08)",
          }}
        >
          <Typography.Text strong>{user?.display_name || user?.username}</Typography.Text>
          <Button icon={<LogoutOutlined />} onClick={logout}>
            Đăng xuất
          </Button>
        </Header>
        <Content style={{ margin: 16 }}>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  );
}
