### Rays and duration

* With `n_rays` empty, Simulate Mono takes Vorländer's count: enough rays for the energy of each direction to come
  within 1 dB, worked out from the room's volume, and at least 20000. Simulate Binaural and Simulate Ambisonics trace
  their own reference with the same count.
* With `duration` empty, Simulate Mono starts from 1.5 times the longest Eyring reverberation time, between 0.5 and
  12 s. While the responses end before two thirds of their T30, it makes them longer, up to 12 s, from the same rays.
  It keeps a duration you give, and warns when that duration cuts the decay.
* Materials without scattering coefficients scatter 0.05 in every band.
* The seed starts at 42, as in the method. Another seed gives another realisation of the rays.

### Running

A simulation takes seconds to minutes, and Grasshopper recomputes a component on every change of its inputs, so
Simulate Mono starts only when you press Run. Until then it passes on the responses of the last run. When the scene
differs from the one of the last run, the message reads "model changed, rerun the simulation", and the components that
use these responses, such as Simulate Binaural and Simulate Ambisonics, show it too.

Simulate Mono does not run while the scene's room is open, and the Scene component shows where it is open.

### Order of the responses

`irs` holds one response per source and receiver: receiver by receiver, with the sources in scene order within each.
