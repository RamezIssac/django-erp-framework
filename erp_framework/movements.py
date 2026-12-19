"""
Movements views: one database view per entity, a UNION ALL over every transaction table with a
foreign key to it. The SQL is generated from model metadata and rebuilt on each ``migrate``.
"""

import sys

from django.apps import apps
from django.core.checks import Error
from django.core.exceptions import FieldDoesNotExist
from django.db import DEFAULT_DB_ALIAS, DatabaseError, connections, models, router, transaction
from django.utils.translation import gettext_lazy as _

from .doc_types import entity_foreign_key, transaction_models

MOVEMENTS_PREFIX = "erp_movements_"
LEGACY_PREFIX = "erp_ledger_"  # earlier name of these views, dropped by every migrate
SUPPORTED_VENDORS = ("postgresql", "sqlite")
NUMERIC_FIELDS = (models.IntegerField, models.DecimalField, models.FloatField)


class MovementsModel(models.Model):
    """Columns shared by every movements model; ``entity_movements()`` adds the entity foreign key."""

    id = models.TextField(primary_key=True)
    date = models.DateTimeField(_("Date"))
    slug = models.SlugField(_("Slug"), max_length=50)
    type = models.CharField(_("Type"), max_length=30)
    value = models.DecimalField(_("Value"), max_digits=19, decimal_places=2)
    content_type = models.ForeignKey(
        "contenttypes.ContentType",
        on_delete=models.DO_NOTHING,
        db_constraint=False,
        related_name="+",
    )
    object_id = models.TextField()

    class Meta:
        abstract = True


def entity_movements(entity, field_name=None, extra_columns=()):
    """
    Return an unmanaged model over the movements view of ``entity`` with the FK ``field_name``
    (default: the entity's model name), plus one decimal column per name in ``extra_columns``.
    Assign it in a models module.
    """
    field_name = field_name or entity._meta.model_name
    taken = {f.name for f in MovementsModel._meta.fields} | {"content_type_id", field_name, f"{field_name}_id"}
    clashes = [name for name in extra_columns if name in taken]
    if clashes or len(set(extra_columns)) != len(extra_columns):
        raise ValueError(f"extra_columns {list(extra_columns)} repeat a name or use one of {sorted(taken)}.")
    meta = {
        "managed": False,
        "db_table": f"{MOVEMENTS_PREFIX}{entity._meta.app_label}_{entity._meta.model_name}",
        "default_permissions": ("view",),
    }
    attrs = {
        "__module__": sys._getframe(1).f_globals.get("__name__", "__main__"),
        "Meta": type("Meta", (), meta),
        "movements_entity": entity,
        "movements_field": field_name,
        field_name: models.ForeignKey(
            entity,
            on_delete=models.DO_NOTHING,
            db_constraint=False,
            related_name="+",
            verbose_name=entity._meta.verbose_name,
        ),
        "movements_extra_columns": tuple(extra_columns),
    }
    for name in extra_columns:
        attrs[name] = models.DecimalField(max_digits=19, decimal_places=2)
    return type(f"{entity.__name__}Movements", (MovementsModel,), attrs)


def movements_models():
    return [model for model in apps.get_models() if issubclass(model, MovementsModel)]


def _is_view_source(model):
    """Return whether ``model`` is unmanaged and reads a view built from its ``movement_view_sql``."""
    return not model._meta.managed and callable(getattr(model, "movement_view_sql", None))


def view_sources():
    """Return the transaction models backed by a view of their own, sorted by label."""
    models = transaction_models(include_proxies=False)  # pragma: no mutate (None is False here)
    return sorted(filter(_is_view_source, models), key=lambda model: model._meta.label_lower)


def source_view_sql(model, connection):
    """Return the CREATE VIEW statement of a view source, its query parameters inlined."""
    sql, params = model.movement_view_sql(connection)
    connection.ensure_connection()
    editor = connection.schema_editor()
    quoted = tuple(editor.quote_value(param) for param in params)
    return f"CREATE VIEW {_quote(model._meta.db_table)} AS\n{sql % quoted}"


def movement_sources(movements_model):
    """Return the models whose tables or views hold the entity foreign key, one per table, sorted by label."""
    owners = {}
    models = transaction_models(include_proxies=False)
    for model in models:
        fk = entity_foreign_key(model, movements_model.movements_field, movements_model.movements_entity)
        owner = fk and fk.model._meta.concrete_model
        if owner in models and (owner._meta.managed or _is_view_source(owner)):
            owners[owner._meta.label_lower] = owner
    return [owners[label] for label in sorted(owners)]


def _quote(name):
    return '"%s"' % name.replace('"', '""')


def _sql_str(value):
    return "'%s'" % value.replace("'", "''")


def _field(model, name):
    try:
        return model._meta.get_field(name)
    except FieldDoesNotExist:
        return None


def _source_select(movements_model, owner, index, connection):
    """Return the SELECT of one source table and the ``{table: {columns}}`` it reads."""
    alias = f"s{index}"
    meta = owner._meta
    joins = {}
    required = {meta.db_table: {meta.pk.column}}

    def column(field_name):
        try:
            field = meta.get_field(field_name)
        except FieldDoesNotExist:
            return None
        holder = field.model._meta.concrete_model
        holder_alias = alias
        if holder is not owner:
            holder_alias = joins.setdefault(holder, f"{alias}p{len(joins) + 1}")
            required.setdefault(holder._meta.db_table, {holder._meta.pk.column})
        required.setdefault(holder._meta.db_table, set()).add(field.column)
        return f"{holder_alias}.{_quote(field.column)}"

    pk = f"{alias}.{_quote(meta.pk.column)}"
    fk = column(movements_model.movements_field)
    ctype = column("polymorphic_ctype") or (
        f"(SELECT {_quote('id')} FROM {_quote('django_content_type')} "
        f"WHERE {_quote('app_label')} = {_sql_str(meta.app_label)} "
        f"AND {_quote('model')} = {_sql_str(meta.model_name)})"
    )
    values = {
        "id": f"{_sql_str(meta.label_lower + '-')} || CAST({pk} AS TEXT)",
        "date": column("date"),
        "slug": column("slug"),
        "type": column("type"),
        "value": column("value"),
        movements_model.movements_field: fk,
        "content_type": ctype,
        "object_id": f"CAST({pk} AS TEXT)",
    }
    for name in movements_model.movements_extra_columns:
        source = column(name) if isinstance(_field(owner, name), NUMERIC_FIELDS) else "0"
        db_type = movements_model._meta.get_field(name).cast_db_type(connection)
        values[name] = f"CAST({source} AS {db_type})"
    projection = ",\n       ".join(
        f"{values[field.name]} AS {_quote(field.column)}"
        for field in movements_model._meta.concrete_fields
    )
    sql = f"SELECT {projection}\nFROM {_quote(meta.db_table)} {alias}"
    for holder, holder_alias in joins.items():
        sql += (
            f"\nJOIN {_quote(holder._meta.db_table)} {holder_alias} "
            f"ON {holder_alias}.{_quote(holder._meta.pk.column)} = {pk}"
        )
    return f"{sql}\nWHERE {fk} IS NOT NULL", required


def _empty_select(movements_model, connection):
    columns = []
    for field in movements_model._meta.concrete_fields:
        expression = "NULL"
        if connection.vendor == "postgresql":
            expression = f"CAST(NULL AS {field.cast_db_type(connection)})"
        columns.append(f"{expression} AS {_quote(field.column)}")
    return "SELECT " + ",\n       ".join(columns) + "\nWHERE 1 = 0"


def build_movements_sql(movements_model, connection, sources=None):
    """Return the CREATE VIEW statement for ``connection`` over ``sources`` (default: all)."""
    vendor = connection.vendor
    if vendor not in SUPPORTED_VENDORS:
        raise NotImplementedError(
            f"Movements views support {', '.join(SUPPORTED_VENDORS)}, not {vendor}."
        )
    if sources is None:
        sources = movement_sources(movements_model)
    selects = [
        _source_select(movements_model, owner, i, connection)[0]
        for i, owner in enumerate(sources)
    ]
    body = "\nUNION ALL\n".join(selects or [_empty_select(movements_model, connection)])
    return f"CREATE VIEW {_quote(movements_model._meta.db_table)} AS\n{body}"


def _views_and_tables(connection):
    with connection.cursor() as cursor:
        table_list = connection.introspection.get_table_list(cursor)
    views = {t.name for t in table_list if t.type == "v"}
    return views, {t.name for t in table_list if t.type == "t"}


def present_sources(movements_model, connection):
    """Return ``(present, missing)`` source models, by the tables, views and columns in the database."""
    views, tables = _views_and_tables(connection)
    tables = views | tables
    described = {}
    present, missing = [], []
    with connection.cursor() as cursor:
        for owner in movement_sources(movements_model):
            required = _source_select(movements_model, owner, 0, connection)[1]
            for table in required.keys() & tables:
                if table not in described:
                    description = connection.introspection.get_table_description(
                        cursor, table
                    )
                    described[table] = {column.name for column in description}
            ok = all(
                table in described and columns <= described[table]
                for table, columns in required.items()
            )
            (present if ok else missing).append(owner)
    return present, missing


def check_extra_columns(checked_models):
    """``erp_framework.E007``: an extra column must be numeric on every source that has it, and exist on one."""
    errors = []
    for model in checked_models:
        sources = movement_sources(model)
        for name in model.movements_extra_columns:
            fields = [(source, _field(source, name)) for source in sources]
            other = [s._meta.label for s, f in fields if f and not isinstance(f, NUMERIC_FIELDS)]
            if other:
                problem = f"is not numeric on {', '.join(other)}"
            elif not any(f for _s, f in fields):
                problem = "is not a field of any source"
            else:
                continue
            errors.append(
                Error(
                    f"Extra column '{name}' of {model._meta.label} {problem}.",
                    obj=model,
                    id="erp_framework.E007",
                )
            )
    return errors


def drop_movement_views(using=DEFAULT_DB_ALIAS):
    """
    Drop the views of the current movements models and every view named with either prefix, then
    the views of the view sources they read.
    """
    connection = connections[using]
    views, _tables = _views_and_tables(connection)
    names = {model._meta.db_table for model in movements_models()}
    prefixes = (MOVEMENTS_PREFIX, LEGACY_PREFIX)
    doomed = sorted(v for v in views if v in names or v.startswith(prefixes))
    doomed += sorted(views & {model._meta.db_table for model in view_sources()} - set(doomed))
    with connection.cursor() as cursor:
        for name in doomed:
            cursor.execute(f"DROP VIEW {_quote(name)}")
    return doomed


def _create_source_view(model, connection):
    """Create the view of ``model`` in a savepoint, and leave it out when a table it reads is missing."""
    try:
        with transaction.atomic(using=connection.alias), connection.cursor() as cursor:  # pragma: no mutate
            cursor.execute(source_view_sql(model, connection))
            cursor.execute(f"SELECT * FROM {_quote(model._meta.db_table)} WHERE 1 = 0")
    except DatabaseError:
        pass


def create_movement_views(using=DEFAULT_DB_ALIAS, verbosity=1, stdout=None):
    """
    Drop and recreate the view sources, then the view of every movements model whose entity table
    exists in ``using``. Return ``[(view name, present sources, missing sources)]``.
    """
    stdout = stdout or sys.stdout
    connection = connections[using]
    drop_movement_views(using)
    for model in view_sources():
        if router.allow_migrate(using, model._meta.app_label, model_name=model._meta.model_name):
            _create_source_view(model, connection)
    tables = _views_and_tables(connection)[1]
    created = []
    for movements_model in movements_models():
        meta = movements_model._meta
        if not router.allow_migrate(using, meta.app_label, model_name=meta.model_name):
            continue
        if movements_model.movements_entity._meta.db_table not in tables:
            continue
        present, missing = present_sources(movements_model, connection)
        with connection.cursor() as cursor:
            cursor.execute(build_movements_sql(movements_model, connection, present))
        created.append((meta.db_table, present, missing))
        if verbosity >= 2:
            stdout.write(
                f"  Movements view {meta.db_table}: {len(present)} source table(s)\n"
            )
        if missing and verbosity >= 1:
            labels = ", ".join(model._meta.label for model in missing)
            stdout.write(
                f"  Movements view {meta.db_table} skips {labels}: table or column not migrated yet\n"
            )
    return created


def _migrated_app_configs():
    return [
        config for config in apps.get_app_configs() if config.models_module is not None
    ]


def drop_movement_views_before_migrate(sender, using, plan=None, **kwargs):
    """``pre_migrate`` receiver: runs once per ``migrate`` command, on its first signal."""
    if plan is not None and sender is _migrated_app_configs()[0]:
        drop_movement_views(using)


def create_movement_views_after_migrate(sender, using, plan=None, verbosity=1, **kwargs):
    """``post_migrate`` receiver: runs once per ``migrate`` command, on its last signal."""
    if plan is not None and sender is _migrated_app_configs()[-1]:
        create_movement_views(using, verbosity=verbosity, stdout=kwargs.get("stdout"))
