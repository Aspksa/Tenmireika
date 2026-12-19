(() => {
  function create() {
    // Paragraphs are appended in DOM reading order. Their in-flow vertical boxes
    // are nonempty and ordered; use current geometry so reflow needs no rebuild.
    const nodes = [];
    const byAnchor = new Map();

    function add(node) {
      const anchor = node?.dataset?.readAnchor;
      if (typeof anchor !== 'string' || !anchor || byAnchor.has(anchor)) return false;
      nodes.push(node);
      byAnchor.set(anchor,node);
      return true;
    }

    function get(anchor) {
      return byAnchor.get(anchor) ?? null;
    }

    function visible(viewportTop,viewportBottom) {
      if (!Number.isFinite(viewportTop) || !Number.isFinite(viewportBottom) ||
          viewportTop>=viewportBottom) return null;
      let low=0, high=nodes.length;
      let candidate, bounds;

      // Lower bound on bottom > viewportTop (paragraphs touching the top
      // border are outside). Retain the winning measurement rather than
      // reading the same node again after the search.
      while (low<high) {
        const middle=low+Math.floor((high-low)/2);
        const box=nodes[middle].getBoundingClientRect();
        if (!Number.isFinite(box.top) || !Number.isFinite(box.bottom)) return null;
        if (box.bottom<=viewportTop) low=middle+1;
        else {
          high=middle;
          candidate=nodes[middle];
          bounds=box;
        }
      }
      return bounds && bounds.top<viewportBottom && bounds.top<bounds.bottom ? candidate : null;
    }

    return {add,get,visible,get size(){return nodes.length;}};
  }

  window.tenReaderIndex={create};
})();
