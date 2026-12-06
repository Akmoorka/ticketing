class EventNotFound(Exception):
    pass


class RoleNotAllowed(Exception):
    pass


class InvalidEvent(Exception):
    pass


class EventNotEditable(Exception):
    pass


class InvalidTransition(Exception):
    pass


class OrganizationNotApproved(Exception):
    pass


class VersionMismatch(Exception):
    pass
