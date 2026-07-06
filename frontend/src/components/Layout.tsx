import {
  ProjectOutlined,
  FileTextOutlined,
  ReadOutlined,
  SearchOutlined,
  SettingOutlined,
  TranslationOutlined
} from "@ant-design/icons";
import { Badge, Layout as AntLayout, Menu, Space, Tag, Typography } from "antd";
import { useEffect, useMemo } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { useSettings } from "../hooks/useSettings";
import { useAppStore } from "../stores/appStore";
import ActiveRunList from "./ActiveRunList";

const { Header, Sider, Content } = AntLayout;

const menuItems = [
  { key: "/translate", label: "번역", icon: <TranslationOutlined /> },
  { key: "/analyze", label: "분석", icon: <SearchOutlined /> },
  { key: "/write", label: "작성", icon: <FileTextOutlined /> },
  { key: "/review", label: "검토", icon: <ReadOutlined /> },
  { key: "/projects", label: "프로젝트", icon: <ProjectOutlined /> },
  { key: "/settings", label: "설정", icon: <SettingOutlined /> }
];

function AppLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const { data: settings } = useSettings();
  const connectionState = useAppStore((state) => state.connectionState);
  // Subscribe to the stable Record and derive the array with useMemo. A
  // selector that returned Object.values(...) directly produced a new array
  // every render, forcing children to re-render and (in pages that put the
  // array in a useEffect dep list) triggering Minified React error #185.
  const activeRunsMap = useAppStore((state) => state.activeRuns);
  const activeRuns = useMemo(() => Object.values(activeRunsMap), [activeRunsMap]);
  const refreshActiveRuns = useAppStore((state) => state.refreshActiveRuns);

  const selectedKey = `/${location.pathname.split("/")[1] || "translate"}`;
  const isConfigured = Boolean(
    settings?.base_url && settings?.model_id && settings?.api_key_set
  );

  const activeRunCount = activeRuns.length;
  const countByModule = useMemo(() => {
    return activeRuns.reduce<Record<string, number>>(
      (accumulator, run) => {
        const moduleName = run.module || "unknown";
        accumulator[moduleName] = (accumulator[moduleName] ?? 0) + 1;
        return accumulator;
      },
      { translate: 0, analyze: 0, write: 0 }
    );
  }, [activeRuns]);

  useEffect(() => {
    void refreshActiveRuns().catch(() => {
      // passive polling; shell should not block on backend errors
    });
    const timer = window.setInterval(() => {
      void refreshActiveRuns().catch(() => {
        // keep polling resilient on transient failures
      });
    }, 5000);
    return () => {
      window.clearInterval(timer);
    };
  }, [refreshActiveRuns]);

  const moduleSummary = useMemo(
    () => [
      { key: "translate", label: "번역", count: countByModule.translate || 0 },
      { key: "analyze", label: "분석", count: countByModule.analyze || 0 },
      { key: "write", label: "작성", count: countByModule.write || 0 }
    ],
    [countByModule]
  );

  const globalSummaryText = activeRunCount > 0 ? `실행 중 작업 ${activeRunCount}건` : "실행 중 작업 없음";

  const handleRunSelect = (run_id: string, module: string, projectCode: string) => {
    const params = new URLSearchParams();
    if (projectCode) {
      params.set("project", projectCode);
    }
    params.set("run_id", run_id);
    const query = params.toString();

    if (module === "translate") {
      navigate(`/translate?${query}`);
    } else if (module === "analyze") {
      navigate(`/analyze?${query}`);
    } else if (module === "write") {
      navigate(`/write?${query}`);
    } else {
      navigate(`/translate?${query}`);
    }
  };

  let connectionText = "미확인";
  let badgeStatus: "success" | "warning" | "error" = "warning";

  if (connectionState === "error") {
    connectionText = "오류";
    badgeStatus = "error";
  } else if (connectionState === "ok") {
    connectionText = "정상";
    badgeStatus = "success";
  } else if (isConfigured) {
    connectionText = "설정됨";
    badgeStatus = "success";
  }

  return (
    <AntLayout className="app-shell">
      <Sider theme="light" width={220}>
        <div style={{ padding: "18px 16px", borderBottom: "1px solid #f0f0f0" }}>
          <Typography.Title level={4} style={{ margin: 0 }}>
            DocPilot
          </Typography.Title>
        </div>
        <Menu
          mode="inline"
          selectedKeys={[selectedKey]}
          items={menuItems}
          onClick={(event) => navigate(event.key)}
          style={{ borderInlineEnd: 0, paddingTop: 8 }}
        />
        <div className="running-run-shell">
          <div className="running-run-shell-title">
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {globalSummaryText}
            </Typography.Text>
          </div>
          <ActiveRunList
            runs={activeRuns}
            onRunSelect={(run) => handleRunSelect(run.run_id, run.module, run.project_code)}
            emptyText="현재 실행 중인 작업이 없습니다."
          />
        </div>
      </Sider>
      <AntLayout>
        <Header className="app-header">
          <Space size={18}>
            <Space size={6}>
              <Typography.Text type="secondary">연결:</Typography.Text>
              <Badge status={badgeStatus} text={connectionText} />
            </Space>
            <Typography.Text type="secondary">
              모델: {settings?.model_id ? settings.model_id : "-"}
            </Typography.Text>
            <Space size={8} className="running-summary">
              <Typography.Text type="secondary">{globalSummaryText}</Typography.Text>
              {moduleSummary.map((item) => (
                <Tag key={item.key} color={item.count > 0 ? "blue" : "default"}>
                  {item.label}: {item.count}
                </Tag>
              ))}
            </Space>
          </Space>
          <Typography.Text type="secondary">DocPilot</Typography.Text>
        </Header>
        <Content className="app-content">
          <Outlet />
        </Content>
      </AntLayout>
    </AntLayout>
  );
}

export default AppLayout;
