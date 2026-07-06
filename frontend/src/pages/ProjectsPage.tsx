import { useEffect, useState } from "react";
import { Button, Card, Col, Empty, Input, Row, Space, Typography } from "antd";
import { useNavigate } from "react-router-dom";
import StatusBadge from "../components/StatusBadge";
import { useProjects } from "../hooks/useProjects";
import { useAppStore } from "../stores/appStore";

function moduleLabel(value: string) {
  if (value === "analyze") {
    return "Analyze";
  }
  if (value === "review") {
    return "Review";
  }
  if (value === "translate") {
    return "Translate";
  }
  return "-";
}

function ProjectsPage() {
  const navigate = useNavigate();
  const setLastModule = useAppStore((state) => state.setLastModule);
  const { data: projects = [], isLoading } = useProjects();
  const [search, setSearch] = useState("");

  useEffect(() => {
    setLastModule("projects");
  }, [setLastModule]);

  const normalizedSearch = search.trim().toLowerCase();
  const filteredProjects = projects
    .filter((project) => {
      if (!normalizedSearch) {
        return true;
      }
      return (
        project.project_code.toLowerCase().includes(normalizedSearch) ||
        (project.project_name || "").toLowerCase().includes(normalizedSearch)
      );
    })
    .sort((a, b) => (a.updated_at < b.updated_at ? 1 : -1));

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      <Card>
        <Input.Search
          allowClear
          placeholder="프로젝트 코드 또는 이름 검색"
          onSearch={(value) => setSearch(value)}
          onChange={(event) => setSearch(event.target.value)}
        />
      </Card>

      {filteredProjects.length === 0 && !isLoading ? (
        <Card>
          <Empty description="표시할 프로젝트가 없습니다." />
        </Card>
      ) : (
        <Row gutter={[16, 16]}>
          {filteredProjects.map((project) => (
            <Col span={12} key={project.project_code}>
              <Card>
                <Typography.Title level={5} style={{ marginTop: 0 }}>
                  {project.project_code} {project.project_name ? ` ${project.project_name}` : ""}
                </Typography.Title>
                <Space direction="vertical" size={4} style={{ marginBottom: 12 }}>
                  <Space>
                    <Typography.Text type="secondary">상태:</Typography.Text>
                    <StatusBadge status={project.status} />
                  </Space>
                  <Typography.Text type="secondary">
                    마지막 모듈: {moduleLabel(project.last_module)}
                  </Typography.Text>
                  <Typography.Text type="secondary">수정일: {project.updated_at}</Typography.Text>
                </Space>
                <Space>
                  <Button onClick={() => navigate(`/review?project=${project.project_code}`)}>
                    Review 열기
                  </Button>
                  <Button onClick={() => navigate(`/analyze?project=${project.project_code}`)}>
                    Analyze 열기
                  </Button>
                </Space>
              </Card>
            </Col>
          ))}
        </Row>
      )}
    </Space>
  );
}

export default ProjectsPage;
