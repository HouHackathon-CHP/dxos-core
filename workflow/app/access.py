# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Verified caller context, compatible with the original three-value identity."""


class Identity(tuple):
    def __new__(cls, user, tenant, roles, application="", resources=(), packages=()):
        result = super().__new__(cls, (user, tenant, roles))
        result.application = application
        result.resources = tuple(resources)
        result.packages = tuple(packages)
        return result

    def allows(self, resource):
        return not self.application or resource in self.resources

    def allows_package(self, package):
        return not self.application or package in self.packages
