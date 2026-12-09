"""More than one project per account.

Every row of customer data (plan rows, baselines, finance, stakeholders, issues, risks) has a
project_id. The account's open project is kept in User.current_project_id; the pages only show
and change rows of that project. The header's project menu switches between projects, and the
Projects page (/projects) creates, renames and deletes them.

Accounts made before projects existed get a first project ("My project") the first time they
open a page, and everything they had saved moves into it.
"""
from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from flask_babel import gettext as _, ngettext
from flask_login import current_user, login_required

from .billing import PLANS, plan_key
from .i18n import tr
from .models import OWNED_MODELS, Baseline, Project, WorkItem, db

bp = Blueprint("projects", __name__)

NAME_MAX = 120


def init_projects(app):
    app.register_blueprint(bp)

    @app.context_processor
    def project_helpers():
        if not getattr(current_user, "is_authenticated", False):
            return {}
        return {"current_project": current_project(current_user), "my_projects": projects_of(current_user)}


def projects_of(user):
    return Project.query.filter_by(user_id=user.id).order_by(Project.id).all()


def project_limit(user):
    return PLANS[plan_key(user)]["projects"]


def current_project(user):
    """The project the account has open, making the first one if it has none yet."""
    cached = g.get("current_project")
    if cached is not None and cached.user_id == user.id:
        return cached
    project = db.session.get(Project, user.current_project_id) if user.current_project_id else None
    if project is None or project.user_id != user.id:
        project = Project.query.filter_by(user_id=user.id).order_by(Project.id).first()
        if project is None:
            project = Project(user_id=user.id, name=tr("My project"))
            db.session.add(project)
            db.session.flush()
        user.current_project_id = project.id
        _adopt_loose_rows(user, project)
        db.session.commit()
    g.current_project = project
    return project


def _adopt_loose_rows(user, project):
    """Rows saved before projects existed have no project: they go into this one."""
    for model in OWNED_MODELS:
        model.query.filter(model.user_id == user.id, model.project_id.is_(None)) \
            .update({"project_id": project.id}, synchronize_session=False)


def in_project(model, user=None):
    """Only the open project's rows of a table."""
    user = user or current_user
    return model.query.filter_by(user_id=user.id, project_id=current_project(user).id)


def owner_fields(user=None):
    """user_id and project_id for a new row: `WorkItem(**owner_fields(), ...)`."""
    user = user or current_user
    return {"user_id": user.id, "project_id": current_project(user).id}


def _my_project_or_404(project_id):
    return Project.query.filter_by(id=project_id, user_id=current_user.id).first_or_404()


def _clean_name(raw):
    return " ".join((raw or "").split())[:NAME_MAX]


def _back(default="main.plans"):
    target = request.form.get("next") or ""
    if target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return redirect(target)
    return redirect(url_for(default))


# ---- Pages ---------------------------------------------------------------------
@bp.get("/projects")
@login_required
def projects():
    mine = projects_of(current_user)
    rows = {p.id: 0 for p in mine}
    for project_id, count in db.session.query(WorkItem.project_id, db.func.count(WorkItem.id)) \
            .filter(WorkItem.user_id == current_user.id).group_by(WorkItem.project_id):
        if project_id in rows:
            rows[project_id] = count
    return render_template("projects.html", projects=mine, rows=rows, limit=project_limit(current_user),
                           current=current_project(current_user), plans=PLANS)


@bp.post("/projects/new")
@login_required
def new_project():
    name = _clean_name(request.form.get("name"))
    if not name:
        flash(_("Give the new project a name."))
        return redirect(url_for("projects.projects"))
    limit = project_limit(current_user)
    if Project.query.filter_by(user_id=current_user.id).count() >= limit:
        key = plan_key(current_user)
        msg = ngettext("Your %(plan)s plan includes %(num)d project.",
                       "Your %(plan)s plan includes up to %(num)d projects.", limit, plan=PLANS[key]["name"])
        if key != "premium":
            nxt = "premium" if key == "pro" else "pro"
            msg += " " + _("%(plan)s allows up to %(n)d.", plan=PLANS[nxt]["name"], n=PLANS[nxt]["projects"])
        else:
            msg += " " + _("Delete a project you no longer need to make room.")
        flash(msg)
        return redirect(url_for("projects.projects"))
    project = Project(user_id=current_user.id, name=name)
    db.session.add(project)
    db.session.flush()
    current_user.current_project_id = project.id
    db.session.commit()
    flash(_("Project “%(name)s” created. It’s empty: start its plan here.", name=name))
    return redirect(url_for("main.plans"))


@bp.post("/projects/open")
@login_required
def open_project():
    project = _my_project_or_404(request.form.get("project_id", type=int))
    current_user.current_project_id = project.id
    db.session.commit()
    return _back()


@bp.post("/projects/<int:project_id>/rename")
@login_required
def rename_project(project_id):
    project = _my_project_or_404(project_id)
    name = _clean_name(request.form.get("name"))
    if name:
        project.name = name
        db.session.commit()
        flash(_("Project renamed to “%(name)s”.", name=name))
    return redirect(url_for("projects.projects"))


@bp.post("/projects/<int:project_id>/delete")
@login_required
def delete_project(project_id):
    project = _my_project_or_404(project_id)
    if Project.query.filter_by(user_id=current_user.id).count() <= 1:
        flash(_("You can’t delete your only project. Rename it instead."))
        return redirect(url_for("projects.projects"))
    # Baselines one by one so their saved copies of the plan go too.
    for baseline in Baseline.query.filter_by(user_id=current_user.id, project_id=project.id):
        db.session.delete(baseline)
    for model in OWNED_MODELS:
        if model is not Baseline:
            model.query.filter_by(user_id=current_user.id, project_id=project.id) \
                .delete(synchronize_session=False)
    name = project.name
    db.session.delete(project)
    if current_user.current_project_id == project.id:
        current_user.current_project_id = None
    db.session.commit()
    g.pop("current_project", None)
    flash(_("Project “%(name)s” and everything in it was deleted.", name=name))
    return redirect(url_for("projects.projects"))
