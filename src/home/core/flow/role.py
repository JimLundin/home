from home.core.flow.vocabulary import Flow, Role
lazy from home.core.ids import ProjectId


def opening(flow: Flow, project: ProjectId) -> str | None:
    return flow.holding(project, Role.IDLE)
