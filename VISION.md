# Vision

django-erp-framework grew out of a pattern seen over years of ERP application work: under every business's documents and accounts sit entities and the transactions that move them.
An entity is something the business keeps account of, such as a customer, an item or a treasury, and a transaction is a dated document that is a plus or a minus to each entity it touches.
Wherever that relation is in place, django-slick-reporting computes on top of it whatever the business needs to know.
Each downstream project's own models, business rules and data are its own story.
The framework's job is to let downstream projects declare and choose what they need without getting in their way, and to give them the hooks and the ecosystem that support each choice.
It serves the developer who builds and maintains a downstream ERP application, and through that developer the people who use it every day: the clerk entering a stock count, the accountant reading a customer balance, and the agent asking on their behalf.
Agent access is part of the core vision: an agent works with the same records, reports and permissions as its user, and with nothing more.
It owns exactly one thing: the layer between a business's entities and transactions and the people and agents who record documents and read reports on them.

## Entities and transactions are the core

A transaction states once how it moves each entity it touches: a sale is a plus for the customer, and a payment is a minus for the customer and a plus for the treasury.
The framework follows the double-entry idea of accounting: accounts are entities, the general ledger is the movement record, and debit and credit are the plus and the minus.
The debit and credit labels are not exact in accounting terms, and the numbers under them are correct.
The idea lives in the framework once, and every downstream project inherits it.
Entry screens, reports and every other surface read the plus and the minus from that one statement, and none of them keeps a copy of its own.
Every declaration is checked for integrity and correctness, and one that cannot be right is refused before it can produce a wrong balance.
For example, a document type that is a plus for the customer in one declaration and a minus in another is refused when the application starts.

## Reporting computes on the relation

Reporting began inside the framework and became its own library, because it serves projects outside ERP as well.
Pure computation lives in slick reporting, and the framework owns entities, documents, the admin and permissions; a concern that needs one of them stays here.
The declarations give slick reporting the ERP's sense of financial reporting: which documents add to an entity, which subtract from it, and what its balance is.
A report belongs to the business record it reports on, and its place in the application and its permissions follow that record.
Aggregation happens wherever it is most practical and efficient, in the database or in Python, and cost is always on guard and kept to a minimum in every report and every entry screen.
A change that makes a report or an entry screen quietly more expensive is a regression.

## Downstream declares, the framework supplies the hooks

A downstream project declares its own entities and transactions on the framework's models, and chooses which parts of the framework it uses.
The common case, an entity, a document with its plus and minus, its entry screen or a report on it, needs nothing more than a declaration.
The developer can also write in code how any part of it works, whenever a declaration is not enough or they want to.
A rule the framework cannot know is written in a hook, at the point in a document's life where it applies.
A downstream project's edge case is built in that project, on those hooks.
Where a downstream project has to work around the framework, the framework owes it a way in: a hook, a declaration, a setting, a class loaded in place of its own, an adapter or another way to override it.

## The admin is the application

The framework has its own ERP admin site, the application the business's own staff work in every day, and a project that hooks in another admin does so by its own decision.
Each business record has one admin, and its list, its form, its lines, its actions, its history and its permissions live there.
Every saved change leaves a record the business can read.
A feature reaches users by extending the admin they already know.
One admin per record is the default, and a project with a good reason for its own set of views builds them without the framework getting in its way.

## One admin, every surface

The entry screen, an API and an agent run the same save, with the same validation, the same hooks and the same record of the change.
A difference between surfaces is stated on that one admin by default, and a project with a reason for a surface of its own builds one.
Forms, lines, actions and permissions are the admin's own on every surface.

## Access is the admin's, everywhere

Every surface that shows or changes data passes through the admin's own access check, whether it is a report page, an export, a print, a help page or an agent's call.
Taking data out of the application, by export or by print, is a permission of its own, and a denied request is refused outright.
A value a user typed is shown as text wherever the framework renders it, and never runs as code.
A new surface ships behind the same access check as the existing ones.
A surface with its own looser gate is a security defect, not a feature.

## Data entry at the speed of the person typing

Most ERP work is entering documents, and the entry screen is a first-class product surface.
Entering many lines at once works like a spreadsheet under the keyboard.
Keyboard navigation follows the reading direction, and right-to-left languages are first-class.
Saving a multi-line entry again updates its lines and never duplicates them.

## The core stays light, integrations stay optional

The core carries what every ERP application needs on top of its entities and transactions, and anything heavier joins as an opt-in.
Agent access is core to the vision and optional to install: a project that does not use it installs nothing for it.
The framework is theme-agnostic, and no admin theme is a requirement of the package.
A dependency that nothing reads is removed.

## Change is visible to the projects downstream

Downstream projects upgrade on the strength of the changelog, and every public addition, removal and changed behavior is named there.
Before a public name is removed, it is generally deprecated with a warning for one minor release.
Every deprecation and removal names its replacement.
The framework supports Django's current long-term support release and its latest release.
It strives to be source agnostic, independent of the database a project's data sits in.

## Scope

django-erp-framework is the foundation for building ERP and business applications, not a ready-made ERP.
Sales, purchases, ledgers and stock belong to the downstream ERP applications built on it, together with their names and their rules.
It is a Django library installed into a project the developer owns, not a hosted service and not a project template.
Report computation belongs to slick reporting, the look of the admin to its theme, and the API and agent protocols to their own library; the framework integrates them and owns the ERP meaning between them.
The framework's meaning shows in the applications built on it, and the tutorial and the demo teach it through a working example.

A change aligns when it lets a developer state a business fact once, as an entity, a transaction or its plus and minus, and see it hold in entry, reports and every surface, gives downstream projects a hook or a declaration where the framework had a fixed behavior, brings a new surface under the admin's existing access check and hooks, makes entering a document or reading a report faster or cheaper, or moves pure computation down into slick reporting.
A change should be resisted when it adds a second admin, a second access gate or a second copy of a business rule, bakes one downstream project's domain into the framework, gets in the way of what a downstream project declares, makes an optional integration or an admin theme mandatory, makes a report or an entry screen quietly more expensive, or changes the public API without naming the change in the changelog.
