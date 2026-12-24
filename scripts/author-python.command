#!/bin/bash
# Use the same loopback classroom and checks as the guided demo without seeding assignments.
set -eu
cd "$(dirname "$0")"
exec ./demo-python.command --empty
