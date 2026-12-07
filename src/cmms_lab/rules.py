"""Rule catalogue: what each rule flags, what it is about, and the likely causes to check.

Review rules (CM001 to CM007) look at how maintenance work is running; data rules (CM008 to
CM013) look at the export itself. Likely causes name work processes, parts, planning and
equipment, never a person: a late PM is a capacity, access or planning question, not a
judgment about the crew.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    id: str
    severity: str  # "review" or "data"
    title: str
    about: str  # asset, craft, plant, priority or file
    hours: str  # which labor hours the finding counts
    causes: tuple[str, ...] = ()


REVIEW = (
    Rule("CM001", "review", "PM compliance below target", "asset",
         "labor on the late PMs (missed PMs carry none)",
         ("crew capacity short in the weeks the PMs fell due (holidays, vacancies, absences)",
          "production would not release the asset for the PM window",
          "the PM needs access, lockout or parts that were not planned ahead",
          "the PM interval or task content no longer fits how the asset runs")),
    Rule("CM002", "review", "Emergency work rising after missed PMs", "asset",
         "labor on the emergency work orders after the missed PM",
         ("lubrication, inspection or adjustment skipped long enough for wear to progress",
          "a PM that was deferred and never caught up after a busy period",
          "a change in duty or operating conditions on the asset",
          "a failure mode the PM tasks do not cover")),
    Rule("CM003", "review", "Repeat failure with the same failure code", "asset",
         "labor on every failure in the chain",
         ("the repair treats a symptom and the root cause remains (alignment, a worn mating "
          "part, a design weakness)",
          "a replacement part of the wrong specification or quality",
          "an operating condition that keeps causing the failure (load, material, setup)",
          "failure codes chosen loosely, grouping different problems under one code")),
    Rule("CM004", "review", "Craft backlog above limit", "craft",
         "not counted: backlog is estimated hours of open work, not labor already spent",
         ("crew capacity below the work coming in (a vacancy, long absence or overtime limit)",
          "a project or shutdown load landing on one craft",
          "work orders waiting on parts or access piling up",
          "estimates on open work orders set too high or never updated")),
    Rule("CM005", "review", "Emergency share of labor above limit", "plant",
         "labor on the emergency work orders in the flagged months",
         ("PMs missed or deferred in the months before",
          "a few assets failing repeatedly",
          "emergency priority used for work that could have been planned",
          "a production push running equipment harder than usual")),
    Rule("CM006", "review", "Schedule compliance below target", "plant",
         "labor on the scheduled work orders not done in their week",
         ("holiday, shutdown or absence weeks scheduled at full capacity",
          "emergency work breaking into the weekly schedule",
          "parts, permits or access not ready when the week started",
          "the scheduled date not updated when a job was moved")),
    Rule("CM007", "review", "Work orders open past their priority target", "priority",
         "labor already logged on the open work orders",
         ("work orders waiting on parts, a contractor or a shutdown window",
          "work that was done but never closed in the CMMS",
          "a priority set at creation that no longer fits the job",
          "too few hours of the craft for the work coming in")),
)
DATA = (
    Rule("CM008", "data", "Completed before created", "file",
         "labor logged on these work orders",
         ("a date typed wrong at entry or a year rolled back",
          "a work order raised after the fact for work already done")),
    Rule("CM009", "data", "Missing failure code on corrective work", "file",
         "labor logged on these work orders",
         ("the failure code is optional at closeout in the CMMS",
          "no code in the list fits the failure that was found")),
    Rule("CM010", "data", "Zero labor hours on completed corrective work", "file",
         "none: these work orders carry no labor",
         ("labor booked to another work order or not booked at all",
          "contractor work recorded without hours")),
    Rule("CM011", "data", "Closed long after the last labor", "file",
         "labor logged on these work orders",
         ("closeout paperwork waiting on a review or sign-off step",
          "work orders left open in the CMMS after the job was done")),
    Rule("CM012", "data", "Closed without a completion date", "file",
         "labor logged on these work orders",
         ("closed in bulk without a completion date",
          "the completion date cleared by an import or a status change")),
    Rule("CM013", "data", "Row left out: unreadable value or unknown reference", "file",
         "none: the row is left out",
         ("a garbled export line or a manual edit to the file",
          "labor booked to a work order missing from the export")),
)
RULES = {r.id: r for r in REVIEW + DATA}
REVIEW_RULES = tuple(r.id for r in REVIEW)
DATA_RULES = tuple(r.id for r in DATA)
