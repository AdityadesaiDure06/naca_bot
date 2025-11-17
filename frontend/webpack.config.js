module.exports = {
	  module: {
		      rules: [
			            {
					            test: /\.m?js$/,
					            exclude: /node_modules\/(?!uuid)/,
					            use: {
							              loader: "babel-loader",
							              options: {
									                  presets: ["@babel/preset-env"]
									                }
							            }
					          }
			          ]
		    }
};

