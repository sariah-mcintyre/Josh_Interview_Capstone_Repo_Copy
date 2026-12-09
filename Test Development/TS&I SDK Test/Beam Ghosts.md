# Beam Ghosts Through the Microscope Objective

## Observation (2026-12-09)

While aligning the PDV probe beam onto a mirror, we checked the beams between the probe fiber and the mirror with an IR card. Without the microscope objective, there were two beams: one going out to the mirror and one coming back from the mirror toward the fiber. With the objective in place, there was still one outgoing beam between the fiber and the objective. On the way back from the objective toward the fiber, though, there were **three** returning beams, for four beams in total.

## Likely Cause

Only one of the three returning beams is the real return from the mirror. The other two are most likely back-reflections (ghosts) from the glass surfaces inside the objective, which never reach the mirror.

- Every air-glass surface in the objective reflects some light straight back: about 4% if uncoated, less with an anti-reflection coating. Objectives are often coated for visible light, so the coating may do little at the PDV's IR wavelength.
- The surfaces are curved, so a reflection goes straight back only when the beam is centered on the objective's axis and square to it. A slightly off-center or tilted beam makes each surface steer its reflection at a different angle, which shows up as separate spots.
- Most surfaces give ghosts too weak, too spread out, or too blocked inside the objective to see. Usually only one or two surfaces near the back of the objective (the side facing the fiber) are bright enough to show up.
- Without the objective, none of these surfaces are in the path, so only the real mirror return appears.
- If the mirror has a protective coating, or there is a coverslip or window in the path, one extra spot could also come from that surface.

## Identifying the Real Return (not yet performed)

1. **Block the mirror.** Put a card between the objective and the mirror. The spot that disappears is the real return; any spot that remains is a ghost from the objective.
2. **Tilt the mirror slightly.** Only the real return moves; the ghosts don't react.
3. **Move the IR card along the beam.** Ghosts from curved surfaces grow or shrink quickly with distance. A well-focused return stays about the same size.

## Alignment Notes

- **Spot spread shows misalignment.** The farther apart the spots, the more the beam is off-center or tilted relative to the objective. Centering the beam and squaring it to the objective pulls the spots together.
- **Cat's-eye effect.** With the mirror at the objective's focus, the objective and mirror act as a retroreflector. The real return always comes back parallel to the outgoing beam. A beam entering a distance *d* off-center returns about *d* off-center on the opposite side, and tilting the mirror shifts it sideways. Center the beam on the objective first, then adjust the mirror tilt and focus to bring the return onto the fiber.
- **Ghosts can reach the fiber.** A ghost that couples back into the fiber adds a constant reflection with no Doppler shift. To check how big it is, measure the return power with the mirror blocked. Tilting the objective by about 1° usually moves the ghosts off the fiber while the real return still comes back.
