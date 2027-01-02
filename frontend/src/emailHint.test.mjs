import {test} from 'node:test';
import assert from 'node:assert/strict';
import {emailHint} from './emailHint.mjs';
test('common slips suggest the address probably meant',()=>{
 for(const [typed,meant] of [['gmial.com','gmail.com'],['gmail.con','gmail.com'],['gmai.com','gmail.com'],['gmail.com.br','gmail.com'],['gmail','gmail.com'],['hotmal.com','hotmail.com'],['hotmial.con','hotmail.com'],['outlok.com','outlook.com'],['yaho.com.br','yahoo.com.br'],['iclod.com','icloud.com']])
  assert.equal(emailHint(` Ana.Silva@${typed} `),`Ana.Silva@${meant}`,typed);
});
test('real, own and unfinished addresses are left alone',()=>{
 for(const email of ['a@gmail.com','a@GMAIL.COM','a@ymail.com','a@mail.com','a@gmx.com','a@hotmail.com.br','a@uol.com.br','a@arena.com.br','a@ufrn.edu.br','a@empresa.com','a@g','a','@gmail.co','a@@gmail.co','','a@exemplo.com'])assert.equal(emailHint(email),'',email);
});
