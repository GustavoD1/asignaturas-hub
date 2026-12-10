import click
from flask.cli import with_appcontext

from app import db
from app.features.auth.models import ROLES
from app.features.auth.repositories import UserRepository


@click.command("user:promote", help="Changes a user's role (admin by default), e.g. to create the first admin.")
@click.argument("email")
@click.option("--role", type=click.Choice(ROLES), default="admin", show_default=True)
@with_appcontext
def user_promote(email, role):
    user = UserRepository().get_by_email(email)
    if user is None:
        raise click.ClickException(f"No user with email {email}.")

    user.role = role
    db.session.commit()
    click.echo(click.style(f"{email} is now {role}.", fg="green"))
