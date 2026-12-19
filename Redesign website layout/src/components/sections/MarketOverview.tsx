import React from 'react';
import { motion } from 'motion/react';
import { 
  AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer 
} from 'recharts';

const data = [
  { name: 'T2', value: 4000 },
  { name: 'T3', value: 3000 },
  { name: 'T4', value: 5000 },
  { name: 'T5', value: 2780 },
  { name: 'T6', value: 1890 },
  { name: 'T7', value: 6390 },
  { name: 'CN', value: 8490 },
];

export const MarketOverview = () => {
  return (
    <section className="py-24 relative" id="market">
       <div className="container mx-auto px-6 relative z-10">
         <div className="text-center mb-16">
           <h2 className="text-3xl md:text-5xl font-bold text-white mb-4">Thị Trường <span className="text-yellow-500">Trực Tuyến</span></h2>
           <p className="text-neutral-400 max-w-2xl mx-auto">Theo dõi biến động thị trường theo thời gian thực với công cụ biểu đồ chuyên sâu.</p>
         </div>

         <div className="grid lg:grid-cols-3 gap-8">
           {/* Chart Card */}
           <div className="lg:col-span-2 bg-neutral-900/40 border border-white/5 rounded-2xl p-6 md:p-8 backdrop-blur-md shadow-2xl">
             <div className="flex justify-between items-center mb-8">
               <div>
                 <h3 className="text-xl font-bold text-white flex items-center gap-2">
                   <span className="w-2 h-2 rounded-full bg-yellow-500" /> 
                   GOLD / USD
                 </h3>
                 <p className="text-neutral-500 text-sm">Cập nhật 2 phút trước</p>
               </div>
               <div className="text-right">
                 <p className="text-2xl font-bold text-white">2,024.50</p>
                 <p className="text-green-500 text-sm flex items-center justify-end gap-1">
                   +1.25% <span className="bg-green-500/20 p-0.5 rounded">▲</span>
                 </p>
               </div>
             </div>
             
             <div className="h-[300px] w-full">
               <ResponsiveContainer width="100%" height="100%">
                 <AreaChart data={data}>
                   <defs>
                     <linearGradient id="colorValue" x1="0" y1="0" x2="0" y2="1">
                       <stop offset="5%" stopColor="#EAB308" stopOpacity={0.3}/>
                       <stop offset="95%" stopColor="#EAB308" stopOpacity={0}/>
                     </linearGradient>
                   </defs>
                   <CartesianGrid strokeDasharray="3 3" stroke="#333" vertical={false} />
                   <XAxis dataKey="name" stroke="#666" tick={{fill: '#666'}} axisLine={false} tickLine={false} />
                   <YAxis stroke="#666" tick={{fill: '#666'}} axisLine={false} tickLine={false} />
                   <Tooltip 
                     contentStyle={{ backgroundColor: '#171717', border: '1px solid #333', borderRadius: '8px' }}
                     itemStyle={{ color: '#EAB308' }}
                   />
                   <Area 
                     type="monotone" 
                     dataKey="value" 
                     stroke="#EAB308" 
                     strokeWidth={2}
                     fillOpacity={1} 
                     fill="url(#colorValue)" 
                   />
                 </AreaChart>
               </ResponsiveContainer>
             </div>
           </div>

           {/* Stats Cards */}
           <div className="space-y-4">
             {[
               { name: "BTC / USD", price: "43,560.20", change: "+2.4%", up: true },
               { name: "ETH / USD", price: "2,240.15", change: "-0.8%", up: false },
               { name: "EUR / USD", price: "1.0924", change: "+0.1%", up: true },
               { name: "JPY / USD", price: "0.0068", change: "-0.5%", up: false },
             ].map((item, idx) => (
               <motion.div 
                 key={idx}
                 whileHover={{ x: 5 }}
                 className="bg-neutral-900/40 backdrop-blur-sm border border-white/5 rounded-xl p-5 flex justify-between items-center cursor-pointer hover:border-yellow-500/30 transition-colors shadow-lg"
               >
                 <div className="flex items-center gap-4">
                   <div className={`w-10 h-10 rounded-lg flex items-center justify-center ${item.up ? 'bg-yellow-500/10' : 'bg-neutral-800'}`}>
                     <span className={`font-bold ${item.up ? 'text-yellow-500' : 'text-neutral-500'}`}>{item.name.charAt(0)}</span>
                   </div>
                   <div>
                     <h4 className="text-white font-semibold">{item.name}</h4>
                     <p className="text-neutral-500 text-xs">Vol: 24M</p>
                   </div>
                 </div>
                 <div className="text-right">
                   <p className="text-white font-medium">{item.price}</p>
                   <p className={`text-xs ${item.up ? 'text-green-500' : 'text-red-500'}`}>{item.change}</p>
                 </div>
               </motion.div>
             ))}
             
             <div className="bg-gradient-to-br from-yellow-500 to-yellow-700 rounded-xl p-6 text-black mt-4 shadow-xl shadow-yellow-900/20">
               <h4 className="font-bold text-lg mb-2">Nâng cấp VIP</h4>
               <p className="text-black/80 text-sm mb-4">Mở khóa toàn bộ công cụ phân tích nâng cao.</p>
               <button className="w-full bg-black text-white py-2 rounded-lg text-sm font-semibold hover:bg-black/80 transition-colors">
                 Tìm hiểu thêm
               </button>
             </div>
           </div>
         </div>
       </div>
    </section>
  );
};
