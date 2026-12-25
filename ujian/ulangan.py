"""Repeated fragments that would make a careless pattern slow. Shared by the timing tests of the services that read data and CI text."""
TELEMETRY = [
    "A1 5.2 kW, ", "k=1 ", "{", "[1,", '{"a":', "a,b\n", "a b\n", "1 kWh ", "10:00 5 kW, ", " | ", "PUE of ", "5.2, ", "R1 5, ", "230 V 5 A ",
    "at 10:00 ", "at ", "-", "\n", "rack ", "a=b ", "1.5 ", "(C) ", "power_kw,", "from 10:00 to 11:00 ", "limit 5 kW ", "10-20 C ",
    "2026-01-01 ", "each ", "02:05 ", "26.8 at 14:00, ", "between 1 and 2 ", "Oslo: 1 kW total, 1 kW IT. ", "Aa Aa ", "cooling 5% of ", "9 L ",
    "below 5 by ", "PUE 1.4 ", "Feed A 4 kW ", "[02:05] p inlet 2\n", "average of 5 ", "no reading at 10:00 ",
]
CI = [
    "| a | b |\n", "stage=a ", "stage=a status=success\n", "1 of 2 lines ", "before: 1 failed\n", "Ran 1 test in 1s\n",
    "a/b@", "a/b#1 ", "a/b ", "github.com/", "gitlab.com/a/", "a: success\n", "- a", "attempt 1: a ", "attempt 1", '{"a":', "{",
    "<testsuite ", 'tests="1" ', "exit code ", "coverage ", "required checks ", "run 1234567 ", "abcdef1 ", "a.. ", "1 passed ", "branch ",
    "@@ -1 +1 @@\n", "minimum ", "\n", " ", "=", "a = ",
]

# Readers that compared every clause or figure with every other one (25 December 2026): seconds of work for one long question.
TELEMETRY += ["limit 5 kW ", "IT is 5 kW and ", "Hall 3 has 24 racks ", "PUE of 1.3 and "]
CI += ["the new run passed. ", "attempt 2 failed, ", "patch 7 failed. ", "before the patch, 5 failed. "]
