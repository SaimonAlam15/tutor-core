"""Imports every module's models so all tables are registered on Base before the first query."""

import app.accounts.models  # noqa: F401
import app.parents.models  # noqa: F401
import app.sessions.models  # noqa: F401
import app.students.models  # noqa: F401
import app.usage.models  # noqa: F401
