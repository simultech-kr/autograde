#!/bin/zsh
# Open the prepared instructor session in an isolated local Chrome profile.
set -eu
exec "${0:A:h}/demo-workbook.command" --catalog "$@"
