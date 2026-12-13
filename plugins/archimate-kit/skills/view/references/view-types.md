# Which kind of view do you make?

> Choose the kind **before** you draft the model (`procedure.md` §3). The kind decides what does and does not belong in the view — and the most common modeling error is not a wrong element type, but two kinds mixed up in one diagram.

| Kind | Shows | Typical use |
|---|---|---|
| **Solution diagram** | the elements and relationships of one solution; the most common kind | "how does this system fit together" |
| **Information model per layer** | one facet of the information perspective per diagram — logical objects, then their physical realization | "what data, and where does it really live" |
| **Deployment overview** | hosting decisions: which node carries which artifact | "where does this run" |
| **Meta diagram** | a way of working or a chain itself, instead of a system | "how does our process work" |
| **Topic diagram** | the architectural crux of one decision point, including transition plateaus | "what must we decide here, and what changes" |

## The cut between two diagrams

As soon as a subject is bigger than one diagram, split by **kind**, not by size. Two diagrams of the same kind that each show half force the reader to put them together; two diagrams of different kinds each answer a question of their own.

The rule for such a split: **they do not redraw each other's internals.** If diagram 1 shows a component from the inside, that component appears on diagram 2 as a single box — and vice versa. If they overlap, you get two half diagrams that both try to show everything, and the reader still has to read both to understand one.

A practical check before you publish: does diagram 2 hold an element that redraws the internals of diagram 1? If so, remove it or revise the cut.

## What is *not* an ArchiMate view

Not every diagram is an ArchiMate view, and it helps to keep that explicit. An overview that shows the *nature* of something — a decision tree, a quadrant, a status overview, a matrix of open issues — needs no ArchiMate semantics and gains nothing from them. Do not force such a diagram into this vocabulary: the element types then come to mean what they do not mean, and the diagram suggests a structure that is not there.

Rule of thumb: can you say of every element *which ArchiMate type* it is and *which relationship* it has with its neighbors, without having to explain that it "really means something else"? Then it belongs here. Otherwise a plain drawing or a table is the right answer.
