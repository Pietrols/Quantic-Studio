# How a drawing becomes a model

For Peter. WP-6.07: the editor for control loops.

## 1. Two documents behind one picture

When you draw a gain, two things are written:

```
model:    {"id": "controller", "type": "gain", "parameters": {"gain": "K"}}
drawing:  {"element": "controller", "x": 280, "y": 0}
```

The engine reads only the first. That is why you can move a block after a run and the result stays valid: the numbers do not depend on where the picture is. If both were one, every tidy-up would make your results look old.

## 2. A change never edits

Every step makes a **new** circuit from the old one:

```
new = connect(old, output, input)
```

The old one is untouched, so undo is only "take the previous one again". Compare it with undo by reverse steps: for every action you would write a second one that takes it back, and one mistake there damages the file.

It sounds wasteful to copy, but only the changed parts are new. Everything else is shared.

## 3. How a line finds its way

A line leaves an output to the right and enters an input from the left. Between them there are a few simple shapes. Each gets a price:

```
price = length
      + 30 for each corner
      + 2000 for each block it crosses
      + 40 per unit of length on top of another line
```

The cheapest wins. This is **optimisation with penalties**, the same idea as in an optimal power flow: what is forbidden is not excluded, it is made so expensive that it is taken only when nothing else exists. You always get a line, even in a crowded drawing.

## 4. The editor does not know the blocks

There is no list "gain has a field K" in the browser. It asks the engine: which elements exist, with which fields, units and limits? The dialog is built from the answer.

The rule behind it: **one fact, one place**. Two lists that should be equal will differ one day.

## 5. Your turn

1. New project, tab Circuits, new circuit.
2. Press `/`, type `step`, Enter. Then `sum`, `gain`, `integrator`, `scope`.
3. Join them with `C`, and lead the output of the integrator back to the second input of the sum.
4. Look at the list below the sheet. What does it still ask for?

Answer to 4: the sum adds both inputs as long as its signs are `++`. The list is empty, because the model is complete. But the feedback is positive, and the output will run away. **Complete is not correct.** Set the signs to `+-`.
