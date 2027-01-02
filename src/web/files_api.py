"""`/api/files/*`: the read-only file panel routes (logic in `src.service.files`)."""
from __future__ import annotations

import posixpath
import urllib.parse
import uuid
from typing import Callable

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict

from src.config.git_pins import GitPinsFull, validate_pin
from src.service.files import BACKEND_PREFIX, FileError, FileGrants, FilePanel
from src.service.git_projects import FILE_STATE_KINDS, commit_diff_validator, commit_validator, file_diff_request, status_validator
from src.utils.file_kinds import file_kind

SID_KEY = "files_sid"
FILE_STATE_HEADER = "X-Git-File-State"


class GrantIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    backend: str


class PinIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    root: str
    path: str = ""


def session_id(request: Request) -> str:
    sid = request.session.get(SID_KEY)
    if not sid:
        sid = request.session[SID_KEY] = uuid.uuid4().hex
    return sid


def matches_validator(header: str | None, tag: str) -> bool:
    """Weak comparison of an `If-None-Match` value (a list of entity tags or `*`) with `tag`; malformed items never match."""
    if not header:
        return False
    opaque = tag.removeprefix("W/")
    for item in header.split(","):
        item = item.strip()
        if item == "*" or item.removeprefix("W/") == opaque:
            return True
    return False


def load_panel(service, agent: str, owner: str, grants: FileGrants, sid: str) -> FilePanel:
    """The agent's roots: its readable sources and, with the terminal group, its backends' sessions."""
    from src.agent.tools import chat_folder_options
    from src.agent.toolsets.terminal import build_terminal_tools
    from src.config.ceiling import restrict_config
    from src.config.loader import load_agent
    from src.core.sources.registry import SourceRegistry

    service._owned_agent(owner, agent)
    config = load_agent(owner, agent)
    sources = SourceRegistry.for_agent(config.user_id, config.id, **chat_folder_options(config))
    sessions = None
    if config.tools and "terminal" in set(config.tool_groups or ()):
        tools = build_terminal_tools(restrict_config(config))
        sessions = getattr(tools[0], "sessions", None) if tools else None
    return FilePanel(owner, agent, sources, sessions, grants, sid)


def build_router(service, current_user: Callable, grants: FileGrants) -> APIRouter:
    router = APIRouter()

    def panel(request: Request, agent: str, owner: str) -> FilePanel:
        return load_panel(service, agent, owner, grants, session_id(request))

    def respond(call: Callable[[], Response | dict]):
        try:
            return call()
        except FileError as exc:
            return JSONResponse(exc.body, status_code=exc.status)

    def agent_param(agent: str = Query(..., min_length=1)) -> str:
        return agent

    def owner_of(agent: str = Depends(agent_param), user_id: str = Depends(current_user)) -> str:
        return service.agent_owner(user_id, agent)

    @router.get("/api/files/roots")
    async def roots(request: Request, agent: str = Depends(agent_param), owner: str = Depends(owner_of)):
        return await run_in_threadpool(lambda: respond(lambda: {"roots": panel(request, agent, owner).roots()}))

    @router.get("/api/files/list")
    async def list_files(request: Request, root: str = "", path: str = "", agent: str = Depends(agent_param),
                         owner: str = Depends(owner_of)):
        return await run_in_threadpool(lambda: respond(lambda: panel(request, agent, owner).list(root, path)))

    @router.get("/api/files/resolve")
    async def resolve(request: Request, root: str = "", path: str = "", agent: str = Depends(agent_param),
                      owner: str = Depends(owner_of)):
        return await run_in_threadpool(lambda: respond(lambda: panel(request, agent, owner).resolve(root, path)))

    @router.get("/api/files/info")
    async def info(request: Request, root: str = "", path: str = "", agent: str = Depends(agent_param),
                   owner: str = Depends(owner_of)):
        return await run_in_threadpool(lambda: respond(lambda: panel(request, agent, owner).info(root, path)))

    @router.get("/api/files/content")
    async def content(request: Request, root: str = "", path: str = "", download: int = 0,
                      agent: str = Depends(agent_param), owner: str = Depends(owner_of)):
        def run():
            name, data = panel(request, agent, owner).content(root, path)
            kind, mime = file_kind(name)
            headers = {"X-Content-Type-Options": "nosniff"}
            if kind == "html" or name.lower().endswith(".svg"):
                headers["Content-Security-Policy"] = "sandbox"
            quoted = urllib.parse.quote(posixpath.basename(name))
            headers["Content-Disposition"] = f"{'attachment' if download else 'inline'}; filename*=UTF-8''{quoted}"
            return Response(data, media_type=mime, headers=headers)
        return await run_in_threadpool(lambda: respond(run))

    @router.get("/api/files/git/project")
    async def git_project(request: Request, root: str = "", path: str = "", agent: str = Depends(agent_param),
                          owner: str = Depends(owner_of)):
        return await run_in_threadpool(lambda: respond(lambda: panel(request, agent, owner).git_project(root, path)))

    @router.get("/api/files/git/status")
    async def git_status(request: Request, root: str = "", path: str = "", file: str = "", kind: str = "",
                         agent: str = Depends(agent_param), owner: str = Depends(owner_of)):
        """The status; with `If-None-Match` of a validator from an earlier answer, 304 when the answer is unchanged.

        With `file` and `kind` (`staged`, `unstaged`, `net`) the same run also returns `X-Git-File-State`, the opaque state of
        that file's diff inputs, on a 200 and on a 304. The whole request runs first (grant, scope, protected paths, audit,
        bounded read), so an error is never a 304.
        """
        def run():
            try:
                answer, state = panel(request, agent, owner).git_status(root, path, file, kind)
            except FileError as exc:
                return JSONResponse(exc.body, status_code=exc.status)
            tag = f'W/"{status_validator(answer)}"'
            headers = {"ETag": tag, "Cache-Control": "private, no-store"}
            if state is not None:
                headers[FILE_STATE_HEADER] = state
            if matches_validator(request.headers.get("if-none-match"), tag):
                return Response(status_code=304, headers=headers)
            return JSONResponse(answer, headers=headers)
        return await run_in_threadpool(run)

    @router.get("/api/files/git/compare")
    async def git_compare(request: Request, root: str = "", path: str = "", ref: str = "", agent: str = Depends(agent_param),
                          owner: str = Depends(owner_of)):
        return await run_in_threadpool(lambda: respond(lambda: panel(request, agent, owner).git_compare(root, path, ref)))

    @router.get("/api/files/git/history")
    async def git_history(request: Request, root: str = "", path: str = "", count: str = "", skip: str = "", tip: str = "",
                          history_branch: str | None = None, agent: str = Depends(agent_param), owner: str = Depends(owner_of)):
        return await run_in_threadpool(lambda: respond(lambda: panel(request, agent, owner).git_history(
            root, path, count, skip, tip, history_branch=history_branch)))

    @router.get("/api/files/git/commit")
    async def git_commit(request: Request, root: str = "", path: str = "", commit: str = "", parent: str = "",
                         history_branch: str | None = None, history_tip: str | None = None,
                         agent: str = Depends(agent_param), owner: str = Depends(owner_of)):
        """One commit's changed files; with `If-None-Match` of an earlier answer, 304 when the answer is unchanged.

        The whole request runs first (grant, scope, protected paths, audit, bounded read), so an error is never a 304, and the
        validator covers the full filtered answer, which includes the HEAD it was read at.
        """
        def run():
            try:
                answer = panel(request, agent, owner).git_commit(
                    root, path, commit, parent, history_branch=history_branch, history_tip=history_tip)
            except FileError as exc:
                return JSONResponse(exc.body, status_code=exc.status)
            tag = f'W/"{commit_validator(answer)}"'
            headers = {"ETag": tag, "Cache-Control": "private, no-store"}
            if matches_validator(request.headers.get("if-none-match"), tag):
                return Response(status_code=304, headers=headers)
            return JSONResponse(answer, headers=headers)
        return await run_in_threadpool(run)

    @router.get("/api/files/git/diff")
    async def git_diff(request: Request, root: str = "", path: str = "", file: str = "", kind: str = "", ref: str = "",
                       commit: str = "", parent: str = "", history_branch: str | None = None, history_tip: str | None = None,
                       agent: str = Depends(agent_param), owner: str = Depends(owner_of)):
        """The diff of one tracked file; private content, so no response (error included) may be cached.

        A `commit` diff also carries a weak `ETag` over the whole filtered answer and answers a matching `If-None-Match` with 304 after
        the full request ran; every kind sends no-store.
        """
        def run():
            def read():
                file_diff_request(file, kind, ref, commit, parent, history_branch, history_tip)
                active = panel(request, agent, owner)
                # the baseline comes from the diff script itself, taken before it reads the diff: an edit in between shows as a
                # change at the next poll, never as a miss
                if kind in FILE_STATE_KINDS:
                    return active.git_file_diff(root, path, file, kind, ref, commit, parent, baseline=True)
                return active.git_file_diff(root, path, file, kind, ref, commit, parent,
                                            history_branch=history_branch, history_tip=history_tip), None
            answer = respond(read)
            if isinstance(answer, tuple):
                answer, state = answer
                if kind == "commit" and state is None:
                    # a commit file diff is revalidated like the commit detail: the full authorized request ran, the tag covers the
                    # whole filtered answer (HEAD included); an error never reaches this branch
                    tag = f'W/"{commit_diff_validator(answer)}"'
                    headers = {"ETag": tag, "Cache-Control": "private, no-store"}
                    if matches_validator(request.headers.get("if-none-match"), tag):
                        return Response(status_code=304, headers=headers)
                    return JSONResponse(answer, headers=headers)
                response = JSONResponse(answer)
                if state is not None:
                    response.headers[FILE_STATE_HEADER] = state
            else:
                response = answer
            response.headers["Cache-Control"] = "no-store"
            return response
        return await run_in_threadpool(run)

    def pin_identity(root: str, path: str) -> tuple[str, str]:
        """(backend name, normalized folder) of a shortcut, validated like the stored form; only `backend:NAME` roots."""
        if not root.startswith(BACKEND_PREFIX):
            raise FileError(400, "a terminal backend is required")
        try:
            return validate_pin(root[len(BACKEND_PREFIX):], path)
        except ValueError as exc:
            raise FileError(400, "invalid project") from exc

    @router.get("/api/files/git/pins")
    async def list_git_pins(request: Request, agent: str = Depends(agent_param), owner: str = Depends(owner_of),
                            person: str = Depends(current_user)):
        """Saved shortcuts of the caller for this agent; reads local storage and grants only, no backend is contacted."""
        def run():
            files = panel(request, agent, owner)
            pins, hidden = [], 0
            for backend, path in service.git_pins.list(person, agent):
                if backend in files.sessions:
                    pins.append({"root": BACKEND_PREFIX + backend, "path": path, "granted": files._granted(backend)})
                else:
                    hidden += 1
            return {"pins": pins, "hidden": hidden}
        return await run_in_threadpool(lambda: respond(run))

    @router.post("/api/files/git/pins")
    async def add_git_pin(request: Request, body: PinIn, agent: str = Depends(agent_param), owner: str = Depends(owner_of),
                          person: str = Depends(current_user)):
        """Save a shortcut after a successful Git discovery of the folder on a granted backend."""
        def run():
            backend, path = pin_identity(body.root, body.path)
            panel(request, agent, owner).git_project(BACKEND_PREFIX + backend, path)
            try:
                created = service.git_pins.add(person, agent, backend, path)
            except GitPinsFull as exc:
                raise FileError(409, "too many saved projects", code=exc.code) from exc
            return {"root": BACKEND_PREFIX + backend, "path": path, "created": created}
        return await run_in_threadpool(lambda: respond(run))

    @router.delete("/api/files/git/pins")
    async def remove_git_pin(root: str = "", path: str = "", agent: str = Depends(agent_param),
                             owner: str = Depends(owner_of), person: str = Depends(current_user)):
        """Forget a shortcut; needs no grant and no backend."""
        def run():
            backend, folder = pin_identity(root, path)
            return {"root": BACKEND_PREFIX + backend, "path": folder, "removed": service.git_pins.remove(person, agent, backend, folder)}
        return await run_in_threadpool(lambda: respond(run))

    @router.get("/api/files/pdf-page")
    async def pdf_page(request: Request, root: str = "", path: str = "", page: int = 1, width: int = 800,
                       agent: str = Depends(agent_param), owner: str = Depends(owner_of)):
        def run():
            png = panel(request, agent, owner).pdf_page(root, path, page, width)
            return Response(png, media_type="image/png", headers={"X-Content-Type-Options": "nosniff"})
        return await run_in_threadpool(lambda: respond(run))

    @router.post("/api/files/grant")
    async def grant(request: Request, body: GrantIn, agent: str = Depends(agent_param), owner: str = Depends(owner_of)):
        def run():
            panel(request, agent, owner).grant(body.backend)
            return {"ok": True}
        return await run_in_threadpool(lambda: respond(run))

    return router
