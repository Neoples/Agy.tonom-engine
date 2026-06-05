/**
 * Agent Map — D3.js force-directed ajan grafiği.
 */
class AgentMap {
  constructor(containerId) {
    this.container = document.getElementById(containerId);
    this.svg = null;
    this.simulation = null;
    this.tooltip = null;
    this.statusColors = {
      creating: '#525d72',
      running: '#34d399',
      idle: '#8b95a8',
      waiting_permission: '#a78bfa',
      paused: '#fbbf24',
      killed: '#f87171',
      error: '#f87171',
      completed: '#4f8ff7'
    };
    this.templateIcons = {
      denetci: '🔍',
      harmonizator: '✏️',
      reviewer: '✅',
      explorer: '🔭'
    };
    this.lastNodeIds = [];
    this.lastLinkIds = [];
    this._init();
  }

  _init() {
    const { width, height } = this.container.getBoundingClientRect();

    this.svg = d3.select(this.container)
      .append('svg')
      .attr('width', width)
      .attr('height', height);

    // Glow filter
    const defs = this.svg.append('defs');
    const filter = defs.append('filter').attr('id', 'glow');
    filter.append('feGaussianBlur').attr('stdDeviation', 4).attr('result', 'blur');
    filter.append('feMerge').selectAll('feMergeNode')
      .data(['blur', 'SourceGraphic'])
      .enter().append('feMergeNode')
      .attr('in', d => d);

    // Ok işareti tanımla (yön göstergesi)
    defs.append('marker')
      .attr('id', 'arrow')
      .attr('viewBox', '0 -5 10 10')
      .attr('refX', 32)
      .attr('refY', 0)
      .attr('markerWidth', 6)
      .attr('markerHeight', 6)
      .attr('orient', 'auto')
      .append('path')
      .attr('d', 'M0,-5L10,0L0,5')
      .attr('fill', '#4f8ff7');

    this.linkGroup = this.svg.append('g').attr('class', 'links');
    this.nodeGroup = this.svg.append('g').attr('class', 'nodes');

    this.simulation = d3.forceSimulation()
      .force('charge', d3.forceManyBody().strength(-200))
      .force('center', d3.forceCenter(width / 2, height / 2))
      .force('collision', d3.forceCollide().radius(40))
      .force('link', d3.forceLink().id(d => d.id).distance(120))
      .force('boundary', alpha => this._boundaryForce(alpha));

    // Tooltip
    this.tooltip = d3.select(this.container)
      .append('div')
      .attr('class', 'agent-tooltip')
      .style('display', 'none');

    // Resize
    window.addEventListener('resize', () => this._onResize());
  }

  _onResize() {
    const { width, height } = this.container.getBoundingClientRect();
    this.svg.attr('width', width).attr('height', height);
    this.simulation.force('center', d3.forceCenter(width / 2, height / 2));
    this.simulation.alpha(0.3).restart();
  }

  update(agents) {
    const nodes = [];
    const links = [];

    Object.entries(agents).forEach(([id, agent]) => {
      nodes.push({ id, ...agent });
      if (agent.parent_id && agents[agent.parent_id]) {
        links.push({ source: agent.parent_id, target: id });
      }
    });

    // Links
    const link = this.linkGroup.selectAll('line')
      .data(links, d => `${d.source}-${d.target}`);

    link.exit().transition().duration(300).style('opacity', 0).remove();

    link.enter().append('line')
      .attr('class', 'agent-link')
      .attr('marker-end', 'url(#arrow)')
      .style('opacity', 0)
      .transition().duration(500)
      .style('opacity', 0.8);

    // Nodes
    const node = this.nodeGroup.selectAll('g.node')
      .data(nodes, d => d.id);

    // Exit
    node.exit().transition().duration(300)
      .style('opacity', 0)
      .attr('transform', 'scale(0)')
      .remove();

    // Enter
    const enter = node.enter().append('g')
      .attr('class', 'node')
      .style('cursor', 'pointer')
      .on('click', (event, d) => store.selectAgent(d.id))
      .on('mouseenter', (event, d) => this._showTooltip(event, d))
      .on('mouseleave', () => this._hideTooltip())
      .call(d3.drag()
        .on('start', (event, d) => this._dragStart(event, d))
        .on('drag', (event, d) => this._dragging(event, d))
        .on('end', (event, d) => this._dragEnd(event, d)));

    // Outer glow circle
    enter.append('circle')
      .attr('class', 'node-glow')
      .attr('r', 32)
      .attr('fill', 'none')
      .attr('stroke-width', 2)
      .style('filter', 'url(#glow)');

    // Inner circle
    enter.append('circle')
      .attr('class', 'node-inner')
      .attr('r', 22)
      .attr('stroke-width', 2);

    // Icon text
    enter.append('text')
      .attr('class', 'agent-label-inner')
      .attr('text-anchor', 'middle')
      .attr('dy', 5)
      .style('font-size', '16px');

    // Name label
    enter.append('text')
      .attr('class', 'agent-label')
      .attr('text-anchor', 'middle')
      .attr('dy', 38)
      .style('font-size', '12px');

    // Action bubble text
    enter.append('text')
      .attr('class', 'agent-status-bubble')
      .attr('text-anchor', 'middle')
      .attr('dy', 56)
      .style('font-size', '10px')
      .style('opacity', 0);

    // Update all
    const allNodes = enter.merge(node);

    allNodes.select('.node-glow')
      .attr('stroke', d => this.statusColors[d.status] || '#525d72')
      .attr('stroke-opacity', d => d.status === 'waiting_permission' ? 0.6 : 0.2)
      .classed('pulse', d => d.status === 'waiting_permission');

    allNodes.select('.node-inner')
      .attr('fill', d => {
        const color = this.statusColors[d.status] || '#525d72';
        return color + '20';
      })
      .attr('stroke', d => this.statusColors[d.status] || '#525d72');

    allNodes.select('.agent-label-inner')
      .text(d => this.templateIcons[d.template_name] || '◇');

    allNodes.select('.agent-label')
      .text(d => {
        if (d.name) return d.name;
        const shortId = d.id.includes('_') ? d.id.split('_')[1].slice(0, 4) : d.id.slice(0, 4);
        return `${d.template_name}:${shortId}`;
      });

    allNodes.select('.agent-status-bubble')
      .each(function(d) {
        const textElement = d3.select(this);
        const newText = (d.status === 'running' || d.status === 'waiting_permission') && d.current_action 
          ? d.current_action.slice(0, 35) 
          : '';
        const oldText = textElement.text();

        if (newText !== oldText) {
          if (newText === '') {
            // Yazı siliniyorsa: aşağı kayarak kaybolsun
            textElement.transition()
              .duration(200)
              .style('opacity', 0)
              .attr('dy', 66)
              .on('end', function() {
                textElement.text('');
              });
          } else if (oldText === '') {
            // İlk defa yazı geliyorsa: yukarıdan aşağı gelerek belirsin
            textElement
              .text(newText)
              .attr('dy', 46)
              .style('opacity', 0)
              .transition()
              .duration(200)
              .style('opacity', 0.95)
              .attr('dy', 56);
          } else {
            // Yazı değişiyorsa: eski yazı aşağı kayıp kaybolsun, sonra yeni yazı yukarıdan gelip yerleşsin
            textElement.transition()
              .duration(150)
              .style('opacity', 0)
              .attr('dy', 66)
              .on('end', function() {
                textElement.text(newText)
                  .attr('dy', 46);
                
                textElement.transition()
                  .duration(150)
                  .style('opacity', 0.95)
                  .attr('dy', 56);
              });
          }
        }
      });

    // Selection highlight
    allNodes.select('.node-inner')
      .attr('stroke-width', d => d.id === store.selectedAgentId ? 3 : 2);

    const currentNodeIds = nodes.map(n => n.id).sort();
    const currentLinkIds = links.map(l => `${typeof l.source === 'object' ? l.source.id : l.source}-${typeof l.target === 'object' ? l.target.id : l.target}`).sort();

    const hasStructureChange = 
      currentNodeIds.length !== this.lastNodeIds.length ||
      currentLinkIds.length !== this.lastLinkIds.length ||
      !currentNodeIds.every((id, idx) => id === this.lastNodeIds[idx]) ||
      !currentLinkIds.every((id, idx) => id === this.lastLinkIds[idx]);

    this.lastNodeIds = currentNodeIds;
    this.lastLinkIds = currentLinkIds;

    // Simulation
    this.simulation.nodes(nodes).on('tick', () => {
      const { width, height } = this.container.getBoundingClientRect();
      const hardMargin = 30; // Sert sınır (kesinlikle geçilemez)

      nodes.forEach(d => {
        if (d.fx !== null && d.fx !== undefined) {
          d.fx = Math.max(hardMargin, Math.min(width - hardMargin, d.fx));
          d.x = d.fx;
        } else {
          d.x = Math.max(hardMargin, Math.min(width - hardMargin, d.x));
        }

        if (d.fy !== null && d.fy !== undefined) {
          d.fy = Math.max(hardMargin, Math.min(height - hardMargin, d.fy));
          d.y = d.fy;
        } else {
          d.y = Math.max(hardMargin, Math.min(height - hardMargin, d.y));
        }
      });

      this.linkGroup.selectAll('line')
        .attr('x1', d => d.source.x).attr('y1', d => d.source.y)
        .attr('x2', d => d.target.x).attr('y2', d => d.target.y);

      allNodes.attr('transform', d => `translate(${d.x},${d.y})`);
    });

    this.simulation.force('link').links(links);
    
    if (hasStructureChange) {
      this.simulation.alpha(0.4).restart();
    }
  }

  _showTooltip(event, d) {
    const statusEmoji = { running: '🟢', waiting_permission: '🟣', paused: '⏸️', error: '🔴', completed: '✅' };
    const displayName = d.name ? d.name : `${d.template_name}:${d.id.includes('_') ? d.id.split('_')[1].slice(0, 6) : d.id.slice(0, 6)}`;
    this.tooltip
      .style('display', 'block')
      .style('left', (event.offsetX + 20) + 'px')
      .style('top', (event.offsetY - 10) + 'px')
      .html(`
        <strong>${displayName}</strong><br>
        ${statusEmoji[d.status] || '⚪'} ${d.status}<br>
        📋 ${(d.task || '').slice(0, 60)}...
      `);
  }

  _hideTooltip() {
    this.tooltip.style('display', 'none');
  }

  _dragStart(event, d) {
    if (!event.active) this.simulation.alphaTarget(0.3).restart();
    d.fx = d.x; d.fy = d.y;
  }
  _dragging(event, d) { d.fx = event.x; d.fy = event.y; }
  _dragEnd(event, d) {
    if (!event.active) this.simulation.alphaTarget(0);
    d.fx = null; d.fy = null;
  }

  _boundaryForce(alpha) {
    const { width, height } = this.container.getBoundingClientRect();
    if (!width || !height) return;
    const softMargin = 100; // Yumuşak sınır alanı
    const strength = 0.2; // İtme katsayısı
    const nodes = this.simulation.nodes();

    for (let i = 0; i < nodes.length; i++) {
      const node = nodes[i];
      // Sürüklenen ajana kuvvet uygulama
      if (node.fx !== null && node.fx !== undefined) continue;

      if (node.x < softMargin) {
        node.vx += (softMargin - node.x) * strength * alpha;
      } else if (node.x > width - softMargin) {
        node.vx += (width - softMargin - node.x) * strength * alpha;
      }

      if (node.y < softMargin) {
        node.vy += (softMargin - node.y) * strength * alpha;
      } else if (node.y > height - softMargin) {
        node.vy += (height - softMargin - node.y) * strength * alpha;
      }
    }
  }

  animateMessage(senderId, recipientId, message) {
    if (!this.svg) return;
    const nodes = this.simulation.nodes();
    const sender = nodes.find(n => n.id === senderId);
    const recipient = nodes.find(n => n.id === recipientId);

    if (!sender || !recipient) return;

    // Geçici bir çizgi (mesaj hattı) oluştur
    const linkId = `msg-link-${Date.now()}-${Math.random().toString(36).substr(2, 5)}`;
    
    const line = this.svg.append('line')
      .attr('id', linkId)
      .attr('x1', sender.x)
      .attr('y1', sender.y)
      .attr('x2', sender.x)
      .attr('y2', sender.y)
      .attr('stroke', '#a78bfa')
      .attr('stroke-width', 3)
      .attr('stroke-dasharray', '5,5')
      .style('opacity', 0.9)
      .style('filter', 'url(#glow)');

    // Hattı alıcıya doğru uzat
    line.transition()
      .duration(800)
      .attr('x2', recipient.x)
      .attr('y2', recipient.y)
      .on('end', () => {
        // Çizgi ulaştığında alıcı düğümü pulsing yap
        d3.select(this.container).selectAll('g.node')
          .filter(d => d.id === recipientId)
          .select('.node-glow')
          .transition()
          .duration(300)
          .attr('stroke-width', 8)
          .transition()
          .duration(300)
          .attr('stroke-width', 2);
      });

    // Mesaj balonu
    const textId = `msg-text-${Date.now()}`;
    const midX = (sender.x + recipient.x) / 2;
    const midY = (sender.y + recipient.y) / 2 - 15;

    const tooltip = this.svg.append('g')
      .attr('id', textId)
      .attr('transform', `translate(${midX}, ${midY})`)
      .style('opacity', 0);

    const bgRect = tooltip.append('rect')
      .attr('rx', 6)
      .attr('ry', 6)
      .attr('fill', '#1e293b')
      .attr('stroke', '#a78bfa')
      .attr('stroke-width', 1.5)
      .style('filter', 'url(#glow)');

    const txt = tooltip.append('text')
      .attr('fill', '#f8fafc')
      .attr('font-size', '11px')
      .attr('font-family', 'Inter, sans-serif')
      .attr('text-anchor', 'middle')
      .attr('dy', 14)
      .text(message.length > 40 ? message.slice(0, 37) + '...' : message);

    // Text genişliğine göre arka planı ayarla
    setTimeout(() => {
      try {
        const bbox = txt.node().getBBox();
        bgRect
          .attr('x', -bbox.width / 2 - 10)
          .attr('y', 0)
          .attr('width', bbox.width + 20)
          .attr('height', bbox.height + 8);
      } catch (e) {}
    }, 50);

    tooltip.transition()
      .delay(400)
      .duration(400)
      .style('opacity', 1);

    // 4 saniye sonra her şeyi temizle
    setTimeout(() => {
      line.transition().duration(500).style('opacity', 0).remove();
      tooltip.transition().duration(500).style('opacity', 0).remove();
    }, 4000);
  }
}
