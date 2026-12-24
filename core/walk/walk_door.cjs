// Loaded into each Node program of a walk (NODE_OPTIONS, by walk_door.py). What goes to a server of this machine that is not the copy
// lands at the walk's own trap: from the browser by rules of Chromium's, from Node itself where it connects. A browser that has no such
// rules is noted in WALK_LOOSE. A program that is no Node, and one that a test starts, goes where it likes.
'use strict';
const { WALK_RULES: rules, WALK_LOOSE: loose, WALK_HERE: here } = process.env;
const own = Number(process.env.WALK_OWN), trap = Number(process.env.WALK_TRAP);
if (rules && loose && here && trap) {
  const fs = require('fs'), net = require('net'), child = require('child_process'), RULE = '--host-resolver-rules=';
  const ports = new Set(process.env.WALK_PORTS.split(',').map(Number)), names = here.split(',').map((x) => new RegExp('^' + x.split('*').map((y) => y.replace(/[^\w]/g, '\\$&')).join('.*') + '$', 'i'));
  const spawn = child.spawn;
  child.spawn = function (file, args, ...rest) {
    if (Array.isArray(args) && args.some((a) => /^--remote-debugging-/.test(a))) {
      const theirs = args.find((a) => String(a).startsWith(RULE)); // Chromium reads only the last one, so both become one
      args = [...args.filter((a) => a !== theirs), RULE + rules + (theirs ? ',' + theirs.slice(RULE.length) : '')];
    } else if (Array.isArray(args) && args.some((a) => /^-juggler|^--inspector-pipe/.test(a))) {
      fs.appendFileSync(loose, 'x\n'); // Firefox and WebKit have no such rules
    }
    return spawn.call(this, file, args, ...rest);
  };
  require('module').syncBuiltinESMExports();
  const near = (host) => !host || names.some((x) => x.test(String(host).replace(/^\[|\]$/g, '')));
  const stopped = (port, host) => port && !ports.has(port) && (near(host) || (port === own && own !== 80 && own !== 443));
  const listen = net.Server.prototype.listen;
  net.Server.prototype.listen = function (...all) { // what a test serves itself, it may ask itself
    this.once('listening', () => ports.add((this.address() || {}).port));
    return listen.apply(this, all);
  };
  const connect = net.Socket.prototype.connect;
  net.Socket.prototype.connect = function (...all) {
    const to = Array.isArray(all[0]) ? all[0][0] : all[0];
    if (to && typeof to === 'object') {
      if (!to.path && stopped(Number(to.port), to.host)) {
        to.port = trap;
        to.host = '127.0.0.1';
      }
    } else if (stopped(Number(to), typeof all[1] === 'string' ? all[1] : '')) {
      all[0] = trap;
      if (typeof all[1] === 'string') all[1] = '127.0.0.1';
    }
    return connect.apply(this, all);
  };
}
