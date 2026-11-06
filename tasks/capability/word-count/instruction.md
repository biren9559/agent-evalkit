`/app/wordfreq.py` has a stub function `top_words(text, n=3)`. Implement it.

It returns the `n` most frequent words in `text` as a list of `(word, count)` tuples,
most frequent first.

- Words are case-insensitive: "The" and "the" are the same word. Return them in lower case.
- A word is a run of letters, digits and apostrophes. Other characters, such as punctuation, separate words.
  Leading and trailing apostrophes are not part of the word ("'hello'" is "hello"; "don't" stays "don't").
- Words with the same count are ordered alphabetically.
- If there are fewer than `n` distinct words, return all of them. Empty text gives `[]`.

Keep the function signature unchanged.
