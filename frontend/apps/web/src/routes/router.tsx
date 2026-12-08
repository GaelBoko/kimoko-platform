// One route per screen (ARCHITECTURE.md §16.2). Code-based route tree: the frame (Workspace)
// is the root, each screen renders in its outlet.
import { createRootRoute, createRoute, createRouter } from "@tanstack/react-router";

import { DocumentScreen } from "../features/documents/DocumentScreen";
import { DocumentsScreen } from "../features/documents/DocumentsScreen";
import { PageEditor } from "../features/documents/PageEditor";
import { HomeScreen } from "../features/session/HomeScreen";
import { MembersRoute } from "../features/session/MembersRoute";
import { NotFoundScreen } from "../features/session/NotFoundScreen";
import { Workspace } from "../features/session/Workspace";

const rootRoute = createRootRoute({
  component: Workspace,
  notFoundComponent: NotFoundScreen,
});

const homeRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: HomeScreen,
});
const membersRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/members",
  component: MembersRoute,
});
const documentsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/documents",
  component: DocumentsScreen,
});
const documentRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/documents/$documentId",
  component: function DocumentRoute() {
    const { documentId } = documentRoute.useParams();
    return <DocumentScreen key={documentId} documentId={documentId} />;
  },
});

const pageRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/pages/$pageId",
  component: function PageRoute() {
    const { pageId } = pageRoute.useParams();
    return <PageEditor key={pageId} pageId={pageId} />;
  },
});

const routeTree = rootRoute.addChildren([
  homeRoute,
  membersRoute,
  documentsRoute,
  documentRoute,
  pageRoute,
]);

export const createAppRouter = () => createRouter({ routeTree });

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof createAppRouter>;
  }
}
